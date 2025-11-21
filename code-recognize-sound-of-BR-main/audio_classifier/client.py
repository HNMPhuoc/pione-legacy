import os
import uuid
import pickle
import asyncio
import requests
import numpy as np
import tensorflow as tf
import tensorflow_hub as hub
import librosa
import shutil
import uvicorn  # <--- ĐÃ THÊM DÒNG NÀY ĐỂ SỬA LỖI
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from tensorflow.keras import layers, models

# ==========================================
# 1. CẤU HÌNH CLIENT
# ==========================================
class ClientConfig:
    PORT = 8000
    ADMIN_URL = "http://localhost:3002" 
    
    # ⚠️ ĐIỀN API KEY CỦA BẠN (Pinata)
    PINATA_API_KEY = "pinJSONToIPFS"
    PINATA_SECRET_API_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ1c2VySW5mb3JtYXRpb24iOnsiaWQiOiI1OTRlYTQ0MS1lY2U1LTRiMzEtYTA1ZC0wMDEyZDA2YWM3ZmIiLCJlbWFpbCI6Imh1eW5ocGh1dGhpZW40NDIxQGdtYWlsLmNvbSIsImVtYWlsX3ZlcmlmaWVkIjp0cnVlLCJwaW5fcG9saWN5Ijp7InJlZ2lvbnMiOlt7ImRlc2lyZWRSZXBsaWNhdGlvbkNvdW50IjoxLCJpZCI6IkZSQTEifSx7ImRlc2lyZWRSZXBsaWNhdGlvbkNvdW50IjoxLCJpZCI6Ik5ZQzEifV0sInZlcnNpb24iOjF9LCJtZmFfZW5hYmxlZCI6ZmFsc2UsInN0YXR1cyI6IkFDVElWRSJ9LCJhdXRoZW50aWNhdGlvblR5cGUiOiJzY29wZWRLZXkiLCJzY29wZWRLZXlLZXkiOiJmNDI0YzA2ODcwYzJhMDM3MWM0YiIsInNjb3BlZEtleVNlY3JldCI6IjE3Y2YzMGU4MmEzM2M4OTlhM2M4ZTA2YzU5ZGFiYzYyNjQyMjg4NDlmMDA2NThiMTFlNGVhNmI3YmM1NmJjNTMiLCJleHAiOjE3OTQ2NDc4OTB9.McFMz7iXvdhlNYdeKB7-qEE-s40UlaSn6VSLIOWvVWQ"
    
    MODEL_URL = "https://tfhub.dev/google/yamnet/1"
    SAMPLE_RATE = 16000
    TEMP_DIR = "client_temp_audio"
    DANGER_KEYWORDS = ["scream", "glass", "break", "help", "thud", "crash"]

# ==========================================
# 2. CORE AI (Tối ưu hóa Blocking I/O)
# ==========================================
tf.get_logger().setLevel("ERROR")

class ClientAI:
    _instance = None
    def __new__(cls):
        if cls._instance is None:
            print("🔹 Client: Đang khởi động AI Core...")
            cls._instance = super(ClientAI, cls).__new__(cls)
            # Load YAMNet (Nặng, load 1 lần duy nhất)
            cls._instance.yamnet = hub.load(ClientConfig.MODEL_URL)
            cls._instance.local_model = cls._instance._create_model()
            
            # Executor để chạy việc nặng trong luồng riêng (tránh lag socket)
            cls._instance.executor = ThreadPoolExecutor(max_workers=3)
            
            try:
                class_map_path = cls._instance.yamnet.class_map_path().numpy()
                with tf.io.gfile.GFile(class_map_path) as f:
                    cls._instance.class_names = [x.split(',')[-1].strip() for x in f.readlines()]
            except: cls._instance.class_names = []
            print("✅ AI Core đã sẵn sàng!")
        return cls._instance

    def _create_model(self):
        model = models.Sequential([
            layers.Input(shape=(1024,)),
            layers.Dense(256, activation="relu"),
            layers.Dropout(0.3),
            layers.Dense(128, activation="relu"),
            layers.Dense(2, activation="softmax")
        ])
        model.compile(optimizer="adam", loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        return model

    def _predict_sync(self, file_path):
        """Hàm xử lý đồng bộ (Blocking) - Chạy ngầm"""
        try:
            # Load file âm thanh (Rất nặng I/O)
            wav, sr = librosa.load(file_path, sr=ClientConfig.SAMPLE_RATE, mono=True)
            wav = wav.astype(np.float32)
            
            # Inference YAMNet
            scores, embeddings, _ = self.yamnet(wav)
            
            # Logic detect
            mean_scores = np.mean(scores.numpy(), axis=0)
            top_idx = np.argsort(mean_scores)[::-1][0]
            label = self.class_names[top_idx]
            conf = float(mean_scores[top_idx])
            
            is_danger = any(k in label.lower() for k in ClientConfig.DANGER_KEYWORDS) and conf > 0.2
            return {"label": label, "confidence": conf, "is_dangerous": is_danger}
        except Exception as e:
            print(f"❌ Prediction Error: {e}")
            return {"error": str(e)}

    async def predict_realtime_async(self, file_path):
        """Wrapper bất đồng bộ: Đẩy việc nặng sang thread khác"""
        loop = asyncio.get_event_loop()
        # Chạy hàm _predict_sync trong ThreadPool để không chặn WebSocket loop
        return await loop.run_in_executor(self.executor, self._predict_sync, file_path)

    def run_training_cycle(self):
        """Chu trình training chạy ngầm (Background Task)"""
        print("🏋️ [TRAINING] Bắt đầu chu trình học Local...")
        
        # 1. Pull Global Model
        try:
            resp = requests.get(f"{ClientConfig.ADMIN_URL}/api/global-model/latest", timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                weights = pickle.loads(bytes.fromhex(data["weights_blob"]))
                self.local_model.set_weights(weights)
                print("✅ [TRAINING] Đã đồng bộ Model từ Admin.")
        except Exception as e:
            print(f"⚠️ [TRAINING] Không kết nối được Admin ({e}), dùng model hiện tại.")

        # 2. Train (Giả lập dữ liệu)
        X_mock = np.random.random((50, 1024)).astype(np.float32)
        y_mock = np.random.randint(0, 2, 50)
        self.local_model.fit(X_mock, y_mock, epochs=3, verbose=0)
        print("✅ [TRAINING] Học xong trên dữ liệu local.")

        # 3. Upload to IPFS
        if "YOUR_" in ClientConfig.PINATA_API_KEY:
            print("⚠️ [IPFS] Chưa cấu hình Key Pinata, bỏ qua bước upload.")
            return None

        try:
            weights = self.local_model.get_weights()
            filename = f"weights_{uuid.uuid4()}.pkl"
            with open(filename, "wb") as f: pickle.dump(weights, f)
            
            print("☁️ [IPFS] Đang upload model...")
            cid = self._upload_ipfs(filename)
            
            if os.path.exists(filename): os.remove(filename)
            
            if cid:
                print(f"🎉 [IPFS] Đã tạo CID thành công: {cid}")
                # Ở đây bạn có thể gọi webhook báo cho Admin hoặc Smart Contract
                return cid
        except Exception as e:
            print(f"❌ [IPFS] Lỗi quy trình upload: {e}")
        return None

    def _upload_ipfs(self, filepath):
        url = "https://api.pinata.cloud/pinning/pinFileToIPFS"
        headers = {
            "pinata_api_key": ClientConfig.PINATA_API_KEY,
            "pinata_secret_api_key": ClientConfig.PINATA_SECRET_API_KEY
        }
        try:
            with open(filepath, "rb") as f:
                resp = requests.post(url, files={'file': f}, headers=headers)
                if resp.status_code == 200: return resp.json()['IpfsHash']
        except Exception: pass
        return None

client_ai = ClientAI()

# ==========================================
# 3. CLIENT SERVER APP
# ==========================================
app = FastAPI(title="Client Edge Node")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Tạo folder temp khi khởi động
os.makedirs(ClientConfig.TEMP_DIR, exist_ok=True)

@app.websocket("/ws/audio-detect")
async def audio_socket(websocket: WebSocket):
    await websocket.accept()
    print("✅ UI Client Connected")
    try:
        while True:
            # Nhận data từ UI
            data = await websocket.receive_bytes()
            
            # Lưu file tạm (async IO hoặc thread pool nếu cần, nhưng write file nhỏ thì ok)
            filename = f"{uuid.uuid4()}.webm"
            path = os.path.join(ClientConfig.TEMP_DIR, filename)
            with open(path, "wb") as f: f.write(data)
            
            try:
                # 🔥 QUAN TRỌNG: Dùng hàm async wrapper để không lag socket
                res = await client_ai.predict_realtime_async(path)
                
                if not res.get("error"):
                    evt = "danger_sound" if res["is_dangerous"] else "normal"
                    await websocket.send_json({"event": evt, "data": res})
            finally:
                # Dọn dẹp ngay
                if os.path.exists(path): os.remove(path)
                
    except WebSocketDisconnect:
        print("❌ UI Client Disconnected")
    except Exception as e:
        print(f"❌ Socket Error: {e}")

@app.post("/api/trigger-training")
async def trigger_training(bg_tasks: BackgroundTasks):
    """Trigger từ UI để bắt đầu training"""
    bg_tasks.add_task(client_ai.run_training_cycle)
    return {"message": "Training process started in background."}

if __name__ == "__main__":
    print(f"🚀 Client Node running on port {ClientConfig.PORT}")
    uvicorn.run(app, host="0.0.0.0", port=ClientConfig.PORT)