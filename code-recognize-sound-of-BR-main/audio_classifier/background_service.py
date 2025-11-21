import os
import time
import json
import requests
import schedule
import psycopg2
import datetime
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

# Load biến môi trường
load_dotenv()

# --- CẤU HÌNH TỪ ENV ---
DB_NAME = os.getenv("DB_NAME", "thien-pione")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "shubaka3")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")

PINATA_JWT = os.getenv("PINATA_JWT")
BLOCKCHAIN_SERVER_URL = os.getenv("BLOCKCHAIN_SERVER_URL", "http://localhost:3005")
IOT_WEBHOOK_URL = os.getenv("IOT_WEBHOOK_URL")

# Biến toàn cục lưu trữ IoT Data tạm thời
iot_data_buffer = []

# Helper để convert datetime sang string khi dump JSON
class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (datetime.date, datetime.datetime)):
            return obj.isoformat()
        return super(DateTimeEncoder, self).default(obj)

# ==============================================================================
# 1. MODULE DATABASE BACKUP & IPFS
# ==============================================================================

def upload_to_pinata(json_data, filename="db_backup.json"):
    """Upload JSON lên Pinata IPFS và trả về CID"""
    url = "https://api.pinata.cloud/pinning/pinJSONToIPFS"
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {PINATA_JWT}'
    }
    payload = json.dumps({
        "pinataContent": json_data,
        "pinataMetadata": {
            "name": f"DB_Backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        }
    })

    try:
        response = requests.post(url, headers=headers, data=payload)
        if response.status_code == 200:
            cid = response.json().get("IpfsHash")
            print(f"✅ [Pinata] Upload thành công. CID: {cid}")
            return cid
        else:
            print(f"❌ [Pinata] Lỗi: {response.text}")
            return None
    except Exception as e:
        print(f"❌ [Pinata] Exception: {e}")
        return None

def perform_db_backup():
    """Kết nối DB, lấy toàn bộ dữ liệu, upload IPFS, gửi CID lên Blockchain"""
    print("\n--- 🗄 BẮT ĐẦU SAO LƯU DATABASE ---")
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD, host=DB_HOST, port=DB_PORT
        )
        cursor = conn.cursor(cursor_factory=RealDictCursor)

        # 1. Lấy danh sách bảng
        cursor.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        tables = cursor.fetchall()

        full_backup_data = {
            "timestamp": str(datetime.datetime.now()),
            "database": DB_NAME,
            "tables": {}
        }

        # 2. Lấy dữ liệu từng bảng
        for table in tables:
            table_name = table['table_name']
            cursor.execute(f'SELECT * FROM "{table_name}"')
            rows = cursor.fetchall()
            full_backup_data["tables"][table_name] = rows
            print(f"   -> Đã dump bảng: {table_name} ({len(rows)} dòng)")

        conn.close()

        # 3. Upload lên Pinata
        cid = upload_to_pinata(full_backup_data)

        # 4. Gửi CID vào API Backup của Server Blockchain
        if cid:
            # Lưu ý: API /api/backup/add nhận { data: string }
            # Ta gửi chuỗi "CID: <hash>" hoặc chỉ hash tùy quy ước. Ở đây gửi nguyên CID.
            bc_url = f"{BLOCKCHAIN_SERVER_URL}/api/backup/add"
            resp = requests.post(bc_url, json={"data": f"DB_BACKUP_CID: {cid}"})
            if resp.status_code == 200:
                print(f"🎉 [Blockchain] Đã lưu backup CID thành công! Tx: {resp.json().get('transactionHash')}")
            else:
                print(f"⚠️ [Blockchain] Lỗi lưu backup: {resp.text}")

    except Exception as e:
        print(f"❌ Lỗi quy trình Backup DB: {e}")

# ==============================================================================
# 2. MODULE IOT AGGREGATION
# ==============================================================================

def fetch_iot_data():
    """Gọi Webhook lấy dữ liệu IoT và lưu vào Buffer"""
    print(f"⌚ [IoT] Đang fetch dữ liệu từ Webhook... ({datetime.datetime.now().strftime('%H:%M')})")
    try:
        resp = requests.get(IOT_WEBHOOK_URL, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            # Thêm timestamp lúc fetch
            data['_fetched_at'] = time.time()
            iot_data_buffer.append(data)
            print(f"   -> Đã lưu data. Buffer size: {len(iot_data_buffer)}")
        else:
            print(f"⚠️ [IoT] Webhook lỗi: {resp.status_code}")
    except Exception as e:
        print(f"❌ [IoT] Lỗi fetch: {e}")

def process_and_push_iot_data():
    """Tính trung bình dữ liệu trong Buffer và đẩy lên Blockchain"""
    print("\n--- 📊 TÍNH TOÁN TRUNG BÌNH IOT & ĐẨY BLOCKCHAIN ---")
    
    if not iot_data_buffer:
        print("⚠️ Buffer trống, không có dữ liệu để xử lý.")
        return

    count = len(iot_data_buffer)
    
    # Khởi tạo biến tổng
    sum_hr = 0
    sum_bmi = 0
    sum_sleep = 0
    sum_x = 0
    sum_y = 0
    sum_z = 0
    
    # Duyệt buffer để tính tổng
    for item in iot_data_buffer:
        sum_hr += item.get('heartRate', 0)
        sum_bmi += item.get('bmi', 0)
        sum_sleep += item.get('sleepScore', 0)
        
        pos = item.get('position', {})
        sum_x += pos.get('x', 0)
        sum_y += pos.get('y', 0)
        sum_z += pos.get('z', 0)

    # Lấy trạng thái cuối cùng cho các biến boolean (hoặc logic khác tùy bạn)
    last_record = iot_data_buffer[-1]

    # Tạo object kết quả trung bình
    averaged_data = {
        "report_time": str(datetime.datetime.now()),
        "period_samples": count,
        "avg_position": {
            "x": round(sum_x / count, 2),
            "y": round(sum_y / count, 2),
            "z": round(sum_z / count, 2)
        },
        "avg_heartRate": round(sum_hr / count, 2),
        "avg_bmi": round(sum_bmi / count, 2),
        "avg_sleepScore": round(sum_sleep / count, 2),
        # Trạng thái boolean lấy thời điểm hiện tại (cuối chu kỳ)
        "current_isFalling": last_record.get('isFalling', False),
        "current_isOutside": last_record.get('isOutside', False)
    }

    # Convert object thành string JSON để gửi vào API
    data_string = json.dumps(averaged_data)

    # Gửi lên Blockchain API (/api/iot/add)
    try:
        bc_url = f"{BLOCKCHAIN_SERVER_URL}/api/iot/add"
        # API này yêu cầu body { data: "chuỗi string" }
        resp = requests.post(bc_url, json={"data": data_string})
        
        if resp.status_code == 200:
            print(f"🎉 [IoT] Đã gửi dữ liệu tổng hợp lên Blockchain! Tx: {resp.json().get('transactionHash')}")
            # Xóa buffer sau khi gửi thành công
            iot_data_buffer.clear()
            print("   -> Đã dọn dẹp Buffer.")
        else:
            print(f"⚠️ [IoT] Server từ chối: {resp.text}")
            
    except Exception as e:
        print(f"❌ [IoT] Lỗi gửi Blockchain: {e}")

# ==============================================================================
# 3. MAIN SCHEDULER
# ==============================================================================

def run_scheduler():
    print("🚀 BACKGROUND SERVICE ĐANG CHẠY...")
    print(f"🔗 Kết nối Node.js Server: {BLOCKCHAIN_SERVER_URL}")
    print(f"🔗 IoT Webhook: {IOT_WEBHOOK_URL}")
    
    # 1. Lịch trình IoT: Fetch mỗi 5 phút
    schedule.every(5).minutes.do(fetch_iot_data)

    # 2. Lịch trình IoT: Tính trung bình lúc 12:00 và 00:00 (24h)
    schedule.every().day.at("12:00").do(process_and_push_iot_data)
    schedule.every().day.at("00:00").do(process_and_push_iot_data)

    # 3. Lịch trình Backup Database: Chạy 1 lần mỗi ngày lúc 00:05 (tránh trùng IoT)
    # Hoặc nếu muốn chạy ngay khi khởi động thì bỏ comment dòng dưới
    # perform_db_backup() 
    schedule.every().day.at("00:05").do(perform_db_backup)

    while True:
        schedule.run_pending()
        time.sleep(1)

if __name__ == "__main__":
    # Chạy thử fetch 1 lần ngay khi bật để kiểm tra kết nối (Optional)
    # fetch_iot_data() 
    run_scheduler()