import os
import uuid
import shutil
import pickle
import requests
import numpy as np
import tensorflow as tf
import tensorflow_hub as hub
import librosa
from typing import Optional, List, Dict, Any
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException, BackgroundTasks, Path
from fastapi.middleware.cors import CORSMiddleware
from tensorflow.keras import layers, models
from pydantic import BaseModel

# ==========================================
# 1. CONFIGURATION
# ==========================================
class Config:
    HOST = "0.0.0.0"
    PORT = 3002  # Khớp với Postman
    
    # AI & IPFS
    MODEL_URL = "https://tfhub.dev/google/yamnet/1"
    SAMPLE_RATE = 16000
    TEMP_DIR = "temp_audio"
    IPFS_GATEWAY = "https://gateway.pinata.cloud/ipfs/"
    
    # Federated Learning
    MIN_CLIENTS_TO_AGGREGATE = 2  # Tự động Merge khi đủ 2 người nộp
    GLOBAL_MODEL_PATH = "global_model.h5"

    DANGER_KEYWORDS = [
        "thud", "slam", "whack", "bang", "shatter", "glass", 
        "break", "smash", "scream", "cry", "groan", "moan", 
        "help", "fall", "impact"
    ]

# ==========================================
# 2. CORE LOGIC (YAMNet + Federated)
# ==========================================
tf.get_logger().setLevel("ERROR")

# --- YAMNet Predictor (Giữ nguyên cho Socket) ---
class YamnetPredictor:
    _instance = None
    def __new__(cls):
        if cls._instance is None:
            print("🔹 Loading YAMNet model...")
            cls._instance = super(YamnetPredictor, cls).__new__(cls)
            cls._instance.model = hub.load(Config.MODEL_URL)
            try:
                class_map_path = cls._instance.model.class_map_path().numpy()
                with tf.io.gfile.GFile(class_map_path) as f:
                    raw_names = [ln.strip() for ln in f.readlines()]
                cls._instance.class_names = [x.split(',')[-1].strip() for x in raw_names]
            except: cls._instance.class_names = []
        return cls._instance

    def predict(self, file_path: str, top_k: int = 5):
        try:
            wav, sr = librosa.load(file_path, sr=Config.SAMPLE_RATE, mono=True)
            wav = wav.astype(np.float32)
            scores, embeddings, spectrogram = self.model(wav)
            mean_scores = np.mean(scores.numpy(), axis=0)
            top_indices = np.argsort(mean_scores)[::-1][:top_k]
            
            results = []
            is_dangerous, danger_type = False, ""
            for idx in top_indices:
                lbl = self.class_names[idx]
                conf = float(mean_scores[idx])
                results.append({"label": lbl, "confidence": conf})
                if any(kw in lbl.lower() for kw in Config.DANGER_KEYWORDS) and conf > 0.2:
                    is_dangerous = True
                    danger_type = lbl
            return {"top_results": results, "is_dangerous": is_dangerous, "danger_type": danger_type}
        except Exception as e:
            return {"error": str(e), "is_dangerous": False}

# --- Federated Manager (Xử lý Merge & IPFS) ---
class FederatedManager:
    def __init__(self):
        # Lưu metadata các đóng góp: [{cid, weights, timestamp...}]
        self.contributions_meta = [] 
        # Lưu weights raw để tính toán
        self.pending_weights = []
        self.global_model = self._create_base_model()
        print("🔹 Federated Manager Ready")

    def _create_base_model(self):
        model = models.Sequential([
            layers.Input(shape=(1024,)),
            layers.Dense(256, activation="relu"),
            layers.Dropout(0.3),
            layers.Dense(128, activation="relu"),
            layers.Dense(2, activation="softmax")
        ])
        model.compile(optimizer="adam", loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        return model

    def download_from_ipfs(self, cid):
        try:
            url = f"{Config.IPFS_GATEWAY}{cid}"
            print(f"📥 Downloading: {url}")
            resp = requests.get(url, timeout=60)
            if resp.status_code == 200:
                return pickle.loads(resp.content) # Giả định file pickle
            return None
        except Exception as e:
            print(f"❌ IPFS Error: {e}")
            return None

    def process_cid(self, cid: str):
        weights = self.download_from_ipfs(cid)
        if weights:
            self.pending_weights.append(weights)
            self.contributions_meta.append({"cid": cid, "status": "pending"})
            print(f"✅ Added CID {cid}. Pending: {len(self.pending_weights)}")
            
            # Tự động Merge nếu đủ người
            if len(self.pending_weights) >= Config.MIN_CLIENTS_TO_AGGREGATE:
                self.aggregate_model()
            return True
        return False

    def aggregate_model(self):
        print("🔄 Merging models (FedAvg)...")
        if not self.pending_weights: return
        
        avg_weights = []
        for layer_tuple in zip(*self.pending_weights):
            avg_weights.append(np.mean(np.array(layer_tuple), axis=0))
        
        self.global_model.set_weights(avg_weights)
        self.pending_weights = [] # Reset hàng đợi tính toán
        # Giữ lại meta để tra cứu lịch sử nếu cần
        for item in self.contributions_meta: item["status"] = "merged"
        
        print("🎉 Global Model Merged & Updated!")

    def set_global_model(self, cid: str):
        """Hàm xử lý cho API /api/global-model/set"""
        weights = self.download_from_ipfs(cid)
        if weights:
            self.global_model.set_weights(weights)
            print(f"⚠️ Global Model forced update to CID: {cid}")
            return True
        return False

fl_manager = FederatedManager()

# ==========================================
# 3. API ROUTES
# ==========================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"🚀 Server running on port {Config.PORT}")
    _ = YamnetPredictor()
    os.makedirs(Config.TEMP_DIR, exist_ok=True)
    yield
    if os.path.exists(Config.TEMP_DIR): shutil.rmtree(Config.TEMP_DIR)

app = FastAPI(lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class CIDPayload(BaseModel):
    cid: str

def save_temp(data, ext):
    path = os.path.join(Config.TEMP_DIR, f"{uuid.uuid4()}{ext}")
    with open(path, "wb") as f: f.write(data)
    return path

# --- SOCKET (Realtime Audio) ---
@app.websocket("/ws/audio-detect")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    predictor = YamnetPredictor()
    try:
        while True:
            data = await websocket.receive_bytes()
            path = save_temp(data, ".webm")
            res = predictor.predict(path)
            os.remove(path)
            
            if res.get("error"): continue
            
            evt = "danger_sound" if res["is_dangerous"] else "normal"
            payload = {
                "event": evt,
                "class": res["danger_type"] if res["is_dangerous"] else res["top_results"][0]["label"],
                "confidence": res["top_results"][0]["confidence"]
            }
            await websocket.send_json(payload)
    except WebSocketDisconnect: print("❌ WS Disconnected")

# --- FEDERATED API (Khớp Postman) ---

# 1. Client nộp CID (Postman: "thêm cid")
@app.post("/api/contributions/submit")
async def submit_contribution(body: CIDPayload, bg_tasks: BackgroundTasks):
    print(f"📩 Received Submit: {body.cid}")
    bg_tasks.add_task(fl_manager.process_cid, body.cid)
    # Trả về format khớp Postman
    return {
        "message": "Nộp CID thành công",
        "cidSubmitted": body.cid,
        # Giả lập transaction hash nếu Postman cần field này
        "transactionHash": "0x" + uuid.uuid4().hex 
    }

# 2. Lấy model mới nhất (Postman: "Lấy mô hình cuối")
@app.get("/api/global-model/latest")
async def get_latest_model():
    weights = fl_manager.global_model.get_weights()
    return {
        "version": "latest",
        "weights_blob": pickle.dumps(weights).hex()
    }

# 3. Set model thủ công (Postman: "cập nhật CID của mô hình toàn cục")
@app.post("/api/global-model/set")
async def set_global_model(body: CIDPayload, bg_tasks: BackgroundTasks):
    # Logic: Tải weights từ CID này về và ép Global Model dùng nó
    bg_tasks.add_task(fl_manager.set_global_model, body.cid)
    return {"message": f"Request received to set global model to {body.cid}"}

# 4. Đếm số lượng đóng góp (Postman: "Check số CID được nộp")
@app.get("/api/contributions/count")
async def count_contributions():
    return {
        "count": len(fl_manager.pending_weights),
        "required": Config.MIN_CLIENTS_TO_AGGREGATE,
        "total_history": len(fl_manager.contributions_meta)
    }

# 5. Xem chi tiết (Postman: "Lấy chi tiết CID cụ thể")
@app.get("/api/contributions/details/{idx}")
async def get_details(idx: int = Path(..., title="Index of contribution")):
    try:
        if 0 <= idx < len(fl_manager.contributions_meta):
            return fl_manager.contributions_meta[idx]
        raise HTTPException(status_code=404, detail="Index not found")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=3002)