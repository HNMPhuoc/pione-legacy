import os
import uuid
import math
import shutil
import asyncio
from typing import Optional, List, Dict, Any

import numpy as np
import tensorflow as tf
import tensorflow_hub as hub
import librosa

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager

# ==========================================
# 1. CONFIGURATION
# ==========================================
class Config:
    MODEL_URL = "https://tfhub.dev/google/yamnet/1"
    SAMPLE_RATE = 16000
    TEMP_DIR = "temp_audio"
    # Các từ khóa nguy hiểm trong bộ dữ liệu AudioSet (YAMNet gốc)
    DANGER_KEYWORDS = [
        "thud", "slam", "whack", "bang", "shatter", "glass", 
        "break", "smash", "scream", "cry", "groan", "moan", 
        "help", "fall", "impact"
    ]

# ==========================================
# 2. ML MODEL & LOGIC (YAMNet Predictor)
# ==========================================

tf.get_logger().setLevel("ERROR")

def _clean_label(raw: str) -> str:
    parts = raw.split(",")
    return parts[-1].strip() if parts else raw.strip()

def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))

class YamnetPredictor:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            print("🔹 Loading YAMNet model from TFHub...")
            cls._instance = super(YamnetPredictor, cls).__new__(cls)
            cls._instance.model = hub.load(Config.MODEL_URL)

            # Load class names
            try:
                class_map_path = cls._instance.model.class_map_path().numpy()
                with tf.io.gfile.GFile(class_map_path) as f:
                    raw_names = [ln.strip() for ln in f.readlines()]
                cls._instance.class_names = [_clean_label(x) for x in raw_names]
            except Exception:
                cls._instance.class_names = []
            
            # (Optional) Load custom classifier if exists
            # ... (Giữ nguyên logic load bird_mouse_classifier.h5 nếu bạn cần) ...
            cls._instance.ann_model = None 

        return cls._instance

    def _ensure_waveform(self, waveform: Optional[np.ndarray], file_path: Optional[str]) -> (np.ndarray, int):
        if waveform is not None:
            return np.asarray(waveform, dtype=np.float32).flatten(), Config.SAMPLE_RATE
        if file_path is None:
            raise ValueError("Need waveform or file_path")
        
        # Librosa load
        wav, sr = librosa.load(file_path, sr=Config.SAMPLE_RATE, mono=True)
        return wav.astype(np.float32).flatten(), sr

    def _resample(self, waveform: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        if orig_sr == target_sr:
            return waveform
        return librosa.resample(waveform, orig_sr=orig_sr, target_sr=target_sr)

    def predict(self, file_path: str, top_k: int = 5) -> Dict[str, Any]:
        """
        Dự đoán và trả về kết quả.
        Đặc biệt: Kiểm tra xem có âm thanh nguy hiểm (té ngã/vỡ) không.
        """
        wav, orig_sr = self._ensure_waveform(None, file_path)
        # YAMNet yêu cầu 16k
        yam_wave = self._resample(wav, orig_sr, 16000)

        # Chạy Model
        scores, embeddings, spectrogram = self.model(yam_wave)
        scores = scores.numpy()
        mean_scores = np.mean(scores, axis=0)

        # Lấy Top K labels
        top_indices = np.argsort(mean_scores)[::-1][:top_k]
        yam_top_labels = []
        is_dangerous = False
        danger_type = ""

        for idx in top_indices:
            label = self.class_names[idx]
            conf = float(mean_scores[idx])
            yam_top_labels.append({"label": label, "confidence": conf})

            # === LOGIC PHÁT HIỆN NGUY HIỂM ===
            # Kiểm tra xem label có nằm trong danh sách từ khóa nguy hiểm không
            label_lower = label.lower()
            for kw in Config.DANGER_KEYWORDS:
                if kw in label_lower and conf > 0.15: # Ngưỡng tin cậy thấp một chút cho âm thanh môi trường
                    is_dangerous = True
                    danger_type = label # Vd: "Glass break", "Thud"
                    break

        return {
            "top_results": yam_top_labels,
            "is_dangerous": is_dangerous,
            "danger_type": danger_type
        }

# ==========================================
# 3. UTILS
# ==========================================
def save_temp_file(file_bytes: bytes, ext=".wav") -> str:
    os.makedirs(Config.TEMP_DIR, exist_ok=True)
    filename = f"{uuid.uuid4()}{ext}"
    file_path = os.path.join(Config.TEMP_DIR, filename)
    with open(file_path, "wb") as f:
        f.write(file_bytes)
    return file_path

def cleanup_temp_file(file_path: str):
    if os.path.exists(file_path):
        os.remove(file_path)

# ==========================================
# 4. API APP & ROUTES
# ==========================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🚀 Server starting... Loading AI Models...")
    _ = YamnetPredictor() # Preload model
    os.makedirs(Config.TEMP_DIR, exist_ok=True)
    yield
    print("🛑 Server shutting down... Cleaning up...")
    if os.path.exists(Config.TEMP_DIR):
        shutil.rmtree(Config.TEMP_DIR)

app = FastAPI(title="Smart Audio AI Server", lifespan=lifespan)

# CORS cho phép frontend gọi vào
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- API HTTP Upload (Giữ lại cái cũ của bạn) ---
@app.post("/api/classify")
async def classify_audio_endpoint(file: UploadFile = File(...)):
    content = await file.read()
    file_path = save_temp_file(content, ext=os.path.splitext(file.filename)[1])
    
    predictor = YamnetPredictor()
    result = predictor.predict(file_path)
    
    cleanup_temp_file(file_path)
    return {"status": "success", "result": result}

# --- 🔥 WEBSOCKET CHO REALTIME DETECTION 🔥 ---
@app.websocket("/ws/audio-detect")
async def websocket_audio_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("✅ Client connected to Audio Socket")
    predictor = YamnetPredictor()
    
    try:
        while True:
            # 1. Nhận binary data (blob âm thanh) từ Client
            data = await websocket.receive_bytes()
            
            # 2. Lưu tạm thành file để librosa đọc (WebM hoặc WAV)
            # Frontend thường gửi WebM/Opus hoặc WAV chunks
            temp_path = save_temp_file(data, ext=".webm") 
            
            try:
                # 3. Dự đoán
                result = predictor.predict(temp_path)
                
                # 4. Nếu phát hiện nguy hiểm -> Gửi Alert ngay
                if result["is_dangerous"]:
                    print(f"⚠️ DANGER DETECTED: {result['danger_type']}")
                    await websocket.send_json({
                        "event": "danger_sound",
                        "class": result["danger_type"], # Vd: "Glass breaking"
                        "confidence": result["top_results"][0]["confidence"]
                    })
                else:
                    # (Optional) Gửi log bình thường để debug
                    await websocket.send_json({
                        "event": "normal",
                        "top": result["top_results"][0]["label"]
                    })

            except Exception as e:
                print(f"Error processing audio chunk: {e}")
            finally:
                cleanup_temp_file(temp_path)

    except WebSocketDisconnect:
        print("❌ Client disconnected from Audio Socket")

# Run server: uvicorn main:app --host 0.0.0.0 --port 8002 --reload
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
