import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from ultralytics import YOLO
import numpy as np
import base64
from io import BytesIO
from PIL import Image
import os # Dùng để lấy PORT nếu deploy

# ----------------------------------------------------------------------
# 1. CÀI ĐẶT SERVER VÀ MODEL
# ----------------------------------------------------------------------
app = FastAPI(title="YOLO Real-time Tracking Server")

# Cấu hình CORS
# Rất quan trọng khi bạn chạy Frontend và Backend riêng
# Cho phép Frontend của bạn (ví dụ: http://localhost:3000) gọi đến
origins = [
    "*",
    # Thêm domain production của bạn ở đây
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load model YOLO (chỉ load 1 lần khi server khởi động)
try:
    # 'yolov8n.pt' là model nhỏ nhất (nano)
    # Nếu có GPU mạnh, bạn có thể dùng 'yolov8s.pt' (small)
    model = YOLO("yolov8n.pt") 
    print("✅ Model YOLOv8n đã được load thành công.")
except Exception as e:
    print(f"❌ Lỗi khi load model: {e}")
    # Nếu không load được model, server không có lý do gì để chạy
    exit()

# ----------------------------------------------------------------------
# 2. ENDPOINT: WEBSOCKET TRACKING
# ----------------------------------------------------------------------
@app.websocket("/ws/track")
async def websocket_tracking(websocket: WebSocket):
    """
    Endpoint này nhận frame ảnh (base64) từ client (frontend),
    chạy tracking, và gửi lại tọa độ JSON.
    """
    await websocket.accept()
    print("Client đã kết nối qua WebSocket...")
    
    try:
        while True:
            # 1. Nhận dữ liệu ảnh base64 từ client
            data = await websocket.receive_text()

            # 2. Xử lý ảnh
            # Tách phần header (ví dụ: 'data:image/jpeg;base64,')
            if "," in data:
                data = data.split(",")[1]
            
            # Giải mã base64
            image_bytes = base64.b64decode(data)
            # Dùng PIL để mở ảnh từ bytes
            image = Image.open(BytesIO(image_bytes)).convert("RGB")

            # 3. Chạy YOLO Tracking
            # persist=True để model "nhớ" các đối tượng giữa các frame
            results = model.track(
                source=image, 
                conf=0.3,        # Chỉ lấy đối tượng có độ tin cậy > 30%
                iou=0.5,         # Ngưỡng IOU
                persist=True,    # Giữ ID của đối tượng
                tracker="botsort.yaml", # Sử dụng tracker (mặc định)
                verbose=False    # Tắt log chi tiết khi chạy
            )

            # 4. Trích xuất kết quả và gửi JSON
            output_data = []
            
            # Kiểm tra xem có đối tượng nào được track không
            if results[0].boxes.id is not None:
                # Lấy các thông tin cần thiết
                boxes = results[0].boxes.xyxy.cpu().numpy().astype(int)
                track_ids = results[0].boxes.id.cpu().numpy().astype(int)
                classes = results[0].boxes.cls.cpu().numpy().astype(int)

                for box, track_id, cls_id in zip(boxes, track_ids, classes):
                    label = model.names[cls_id]
                    
                    # ⭐️ CHỈ LỌC VÀ GỬI 'person' (NGƯỜI) ⭐️
                    if label == 'person':
                        output_data.append({
                            "x1": int(box[0]),
                            "y1": int(box[1]),
                            "x2": int(box[2]),
                            "y2": int(box[3]),
                            "track_id": int(track_id),
                            "label": label
                        })

            # 5. Gửi mảng JSON (có thể rỗng) về client
            if output_data:
                print(f"ĐÃ TÌM THẤY: {output_data}")
            await websocket.send_json(output_data)

    except WebSocketDisconnect:
        print("Client đã ngắt kết nối.")
    except Exception as e:
        print(f"Lỗi WebSocket: {e}")
        # Đảm bảo đóng kết nối nếu có lỗi
        await websocket.close(code=1008)

# ----------------------------------------------------------------------
# 3. ENDPOINT: HEALTH CHECK
# ----------------------------------------------------------------------
@app.get("/")
def read_root():
    """
    Endpoint kiểm tra sức khỏe (health check).
    Nếu server chạy, nó sẽ trả về JSON này.
    """
    return {"status": "✅ YOLO Tracking Server is running!"}

# ----------------------------------------------------------------------
# 4. LỆNH CHẠY SERVER
# ----------------------------------------------------------------------
if __name__ == "__main__":
    # Lấy PORT từ biến môi trường (cho deploy) hoặc dùng 8001
    port = int(os.environ.get("PORT", 8001))
    
    print(f"Khởi động Tracking Server tại http://localhost:{port}")
    # Chạy server FastAPI
    # reload=True sẽ tự động khởi động lại server khi bạn sửa code
    # Đổi tên file "tracking_server:app" nếu bạn lưu file với tên khác
    uvicorn.run("tracking_server:app", host="0.0.0.0", port=port, reload=True)