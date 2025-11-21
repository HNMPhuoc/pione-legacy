import os
import pickle
import requests
import numpy as np
import uvicorn
from typing import List
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from tensorflow.keras import layers, models
from pydantic import BaseModel

# ==========================================
# 1. CẤU HÌNH ADMIN SERVER
# ==========================================
class Config:
    HOST = "0.0.0.0"
    PORT = 3002
    # Gateway IPFS (Dùng public gateway của Pinata hoặc Cloudflare)
    IPFS_GATEWAY = "https://gateway.pinata.cloud/ipfs/"
    GLOBAL_MODEL_PATH = "global_model.h5"

# ==========================================
# 2. QUẢN LÝ LOGIC MERGE (AGGREGATOR)
# ==========================================
class AdminAggregator:
    def __init__(self):
        # Tự động load model cũ nếu đã từng chạy (Persistence)
        if os.path.exists(Config.GLOBAL_MODEL_PATH):
            print(f"🔹 Admin: Tìm thấy model cũ '{Config.GLOBAL_MODEL_PATH}', đang load lại...")
            try:
                self.global_model = models.load_model(Config.GLOBAL_MODEL_PATH)
                print("✅ Load model thành công!")
            except Exception as e:
                print(f"⚠️ File model lỗi ({e}), tạo model mới...")
                self.global_model = self._create_base_model()
        else:
            print("🔹 Admin: Chưa có model, khởi tạo mới...")
            self.global_model = self._create_base_model()

    def _create_base_model(self):
        """Tạo kiến trúc model gốc (Phải khớp với Client)"""
        model = models.Sequential([
            layers.Input(shape=(1024,)),
            layers.Dense(256, activation="relu"),
            layers.Dropout(0.3),
            layers.Dense(128, activation="relu"),
            layers.Dense(2, activation="softmax")
        ])
        model.compile(optimizer="adam", loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        return model

    def download_weights(self, cid: str):
        """Tải trọng số từ IPFS"""
        try:
            url = f"{Config.IPFS_GATEWAY}{cid}"
            print(f"📥 Đang tải model từ CID: {cid}")
            # Timeout 30s để tránh treo server nếu IPFS lag
            resp = requests.get(url, timeout=30)
            if resp.status_code == 200:
                return pickle.loads(resp.content)
            print(f"❌ Lỗi tải CID {cid}: Status {resp.status_code}")
            return None
        except Exception as e:
            print(f"❌ Exception khi tải {cid}: {e}")
            return None

    def merge_specific_models(self, cids: List[str]):
        """Logic chính: Merge các model được CHỈ ĐỊNH"""
        print(f"🔄 Bắt đầu quy trình Merge cho {len(cids)} mô hình...")
        collected_weights = []
        
        for cid in cids:
            w = self.download_weights(cid)
            if w: collected_weights.append(w)
        
        if not collected_weights:
            print("⚠️ Không tải được model nào hợp lệ để merge.")
            return False

        print(f"🧮 Đang tính toán trung bình cộng (FedAvg) cho {len(collected_weights)} model...")
        try:
            avg_weights = []
            # Thuật toán FedAvg: Zip từng layer của các model lại và tính mean
            for layer_tuple in zip(*collected_weights):
                avg_weights.append(np.mean(np.array(layer_tuple), axis=0))
            
            # Cập nhật Global Model
            self.global_model.set_weights(avg_weights)
            # Lưu ngay lập tức để tránh mất điện/crash
            self.global_model.save(Config.GLOBAL_MODEL_PATH)
            print(f"🎉 Đã Merge thành công! Global Model đã được cập nhật.")
            return True
        except Exception as e:
            print(f"❌ Lỗi tính toán Merge: {e}")
            return False

    def get_serialized_weights(self):
        return pickle.dumps(self.global_model.get_weights()).hex()

admin_manager = AdminAggregator()

# ==========================================
# 3. API ADMIN
# ==========================================
app = FastAPI(title="Admin Federated Server")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class MergeRequest(BaseModel):
    cids: List[str]

@app.post("/api/merge-selected")
async def merge_selected_models(payload: MergeRequest, bg_tasks: BackgroundTasks):
    """API gọi bởi Admin UI / Smart Contract Trigger"""
    if not payload.cids:
        raise HTTPException(status_code=400, detail="Danh sách CID trống")
    
    print(f"📩 Nhận yêu cầu Merge các CID: {payload.cids}")
    bg_tasks.add_task(admin_manager.merge_specific_models, payload.cids)
    return {"message": "Đang tiến hành Merge trong nền...", "target_cids": payload.cids}

@app.get("/api/global-model/latest")
async def get_global_model():
    """API cho Client tải model về"""
    return {
        "version": "latest",
        "weights_blob": admin_manager.get_serialized_weights()
    }

# API tương thích Postman cũ (Force set model)
@app.post("/api/global-model/set")
async def set_global_model(payload: dict, bg_tasks: BackgroundTasks):
    cid = payload.get("cid")
    if cid:
        bg_tasks.add_task(admin_manager.merge_specific_models, [cid])
    return {"message": f"Đang set model về CID {cid}"}

if __name__ == "__main__":
    print(f"🚀 Admin Server đang chạy tại port {Config.PORT}")
    uvicorn.run(app, host=Config.HOST, port=Config.PORT)