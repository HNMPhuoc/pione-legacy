from fastapi import FastAPI, Depends, HTTPException, status, Header
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
import psycopg2
from psycopg2 import sql
import os
import requests
import uuid
# Giả định file models.py đã được import các model cần thiết
from models import (
    LegacyInput, AchievementInput, DigitalAssetInput, HealthTimelineInput, 
    SuccessOutput, LegacyOutput, AchievementOutput, UserCreate , LoginInput, LoginOutput, 
    UserProfileUpdate, AIAvatarOutput, AIAvatarUpdate, MedicationReminderInput, MedicationReminderOutput
)

# --- CẤU HÌNH DATABASE ---
DB_NAME = os.getenv("DB_NAME", "thien-pione")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "123456")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")

app = FastAPI(title="Legacy AI API Demo")

# --- CẤU HÌNH CORS ---
origins = ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hàm kết nối CSDL (Giữ nguyên)
def get_db_conn():
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            port=DB_PORT
        )
        return conn
    except Exception as e:
        print(f"Lỗi kết nối CSDL: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database connection error")

# ----------------------------------------------------------------------
#                         CƠ CHẾ AUTH DÀNH CHO DEMO (DÙNG HEADER)
# ----------------------------------------------------------------------

# HÀM LẤY USER ID TỪ HEADER (Thay thế JWT)
# Frontend sẽ cần gửi Header: 'X-User-ID': '<user_id_uuid>'
def get_current_user_id(x_user_id: str = Header(..., alias="X-User-ID")) -> uuid.UUID:
    """Xác định người dùng hiện tại bằng cách đọc UUID từ Header 'X-User-ID'."""
    try:
        return uuid.UUID(x_user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Header 'X-User-ID' không phải là định dạng UUID hợp lệ."
        )

# ----------------------------------------------------------------------
#                          AUTHENTICATION & USER
# ----------------------------------------------------------------------

# TẠO NGƯỜI DÙNG (CREATE USER)
@app.post("/api/auth/register", response_model=SuccessOutput, summary="Đăng ký bằng Địa chỉ Ví và Private Key")
def create_user(data: UserCreate):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (data.username,))
            if cur.fetchone():
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Địa chỉ ví này đã được đăng ký.")

            cur.execute("""
                INSERT INTO users (username, private_key, full_name)
                VALUES (%s, %s, %s)
                RETURNING id;
            """, (data.username, data.private_key, data.full_name))
            
            new_id = cur.fetchone()[0]
            conn.commit()
            
            cur.execute("""
                INSERT INTO ai_avatar (user_id) VALUES (%s);
            """, (str(new_id),)) 
            conn.commit()
            
            return SuccessOutput(success=True, id=str(new_id))
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVICE_ERROR, detail=f"Lỗi đăng ký: {e}")
    finally:
        conn.close()

# ĐĂNG NHẬP (LOGIN) - Trả về ID để Frontend lưu
@app.post("/api/auth/login", response_model=LoginOutput, summary="Đăng nhập bằng Địa chỉ Ví và Private Key (Trả về ID)")
def login(data: LoginInput):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id FROM users WHERE username = %s AND private_key = %s;
            """, (data.username, data.private_key))
            
            user_data = cur.fetchone()
            if not user_data:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Địa chỉ ví hoặc Private Key không đúng.")
            
            user_id = user_data[0]
            
            # TRONG DEMO: Trả về ID trực tiếp và một token giả
            return LoginOutput(success=True, user_id=str(user_id), token=f"USER_ID_{user_id}_SENT_VIA_HEADER")
    finally:
        conn.close()

# LẤY THÔNG TIN CÁ NHÂN (GET /api/profile/info)
@app.get("/api/profile/info", summary="Lấy thông tin cơ bản của người dùng")
def get_user_info(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT username, full_name, avatar_url, bio
                FROM users
                WHERE id = %s;
            """, (str(user_id),)) 
            user = cur.fetchone()
            if not user:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Người dùng không tồn tại")
            columns = ['username', 'full_name', 'avatar_url', 'bio']
            return dict(zip(columns, user))
    finally:
        conn.close()

# CẬP NHẬT THÔNG TIN CÁ NHÂN (POST /api/profile/info)
@app.post("/api/profile/info", response_model=SuccessOutput, summary="Cập nhật thông tin cơ bản của người dùng")
def update_user_info(data: UserProfileUpdate, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    updates = []
    params = []
    
    if data.full_name is not None:
        updates.append("full_name = %s")
        params.append(data.full_name)
    if data.bio is not None:
        updates.append("bio = %s")
        params.append(data.bio)
    if data.avatar_url is not None:
        updates.append("avatar_url = %s")
        params.append(data.avatar_url)

    if not updates:
        return SuccessOutput(success=False, id=str(user_id))

    params.append(str(user_id)) 
    
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("UPDATE users SET {} WHERE id = %s").format(
                sql.SQL(', ').join([sql.SQL(u) for u in updates])
            ), params)
            conn.commit()
            return SuccessOutput(success=True, id=str(user_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể cập nhật hồ sơ: {e}")
    finally:
        conn.close()


# ----------------------------------------------------------------------
#                             AI AVATAR
# ----------------------------------------------------------------------

# LẤY TRẠNG THÁI VÀ THÔNG TIN AI AVATAR (GET /api/avatar)
@app.get("/api/avatar", response_model=AIAvatarOutput, summary="Lấy trạng thái và thông tin cá tính của AI Avatar")
def get_ai_avatar_info(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT status, model_version, personality_summary, voice_description, custom_message
                FROM ai_avatar
                WHERE user_id = %s;
            """, (str(user_id),)) 
            avatar_info = cur.fetchone()
            if not avatar_info:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI Avatar chưa được khởi tạo cho người dùng này.")
            
            columns = ['status', 'modelVersion', 'personalitySummary', 'voiceDescription', 'customMessage']
            return dict(zip(columns, avatar_info))
    finally:
        conn.close()

# CẬP NHẬT THÔNG TIN AI AVATAR (POST /api/avatar)
@app.post("/api/avatar", response_model=SuccessOutput, summary="Cập nhật tóm tắt tính cách, giọng nói và lời nhắn cho AI Avatar")
def update_ai_avatar_info(data: AIAvatarUpdate, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    updates = []
    params = []
    
    if data.personality_summary is not None:
        updates.append("personality_summary = %s")
        params.append(data.personality_summary)
    if data.voice_description is not None:
        updates.append("voice_description = %s")
        params.append(data.voice_description)
    if data.custom_message is not None:
        updates.append("custom_message = %s")
        params.append(data.custom_message)

    if not updates:
        return SuccessOutput(success=False, id=str(user_id))

    params.append(str(user_id)) 
    
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("UPDATE ai_avatar SET {}, updated_at = CURRENT_TIMESTAMP WHERE user_id = %s").format(
                sql.SQL(', ').join([sql.SQL(u) for u in updates])
            ), params)
            conn.commit()
            return SuccessOutput(success=True, id=str(user_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể cập nhật AI Avatar: {e}")
    finally:
        conn.close()

# ----------------------------------------------------------------------
#                             HỒ SƠ (PROFILE)
# ----------------------------------------------------------------------

# LẤY LỘ TRÌNH DI SẢN (GET /api/profile/legacy)
@app.get("/api/profile/legacy", response_model=List[LegacyOutput])
def get_legacy_timeline(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT year, title, detail, location
                FROM profile_legacy
                WHERE user_id = %s
                ORDER BY year ASC;
            """, (str(user_id),)) 
            results = cur.fetchall()
            columns = ['year', 'title', 'detail', 'location']
            return [dict(zip(columns, row)) for row in results]
    finally:
        conn.close()

# THÊM CỘT MỐC DI SẢN (POST /api/profile/legacy)
@app.post("/api/profile/legacy", response_model=SuccessOutput)
def add_legacy_milestone(data: LegacyInput, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO profile_legacy (user_id, year, title, detail, location)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id;
            """, (str(user_id), data.year, data.title, data.detail, data.location)) 
            new_id = cur.fetchone()[0]
            conn.commit()
            return SuccessOutput(success=True, id=str(new_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm cột mốc: {e}")
    finally:
        conn.close()

# LẤY THÀNH TỰU/BẰNG CẤP (GET /api/profile/achievements)
@app.get("/api/profile/achievements", response_model=List[AchievementOutput])
def get_achievements(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT year, title, type, institution, image_url
                FROM profile_achievements
                WHERE user_id = %s
                ORDER BY year DESC, created_at DESC;
            """, (str(user_id),)) 
            results = cur.fetchall()
            columns = ['year', 'title', 'type', 'institution', 'image']
            return [dict(zip(columns, row)) for row in results]
    finally:
        conn.close()

SMART_CONTRACT_API_URL = "http://localhost:3002/api/achievements/add"

# THÊM THÀNH TỰU/BẰNG CẤP (POST /api/profile/achievements)
@app.post("/api/profile/achievements", response_model=SuccessOutput)
def add_achievement(data: AchievementInput, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    new_id = None
    metadata_uri = "img.png"
    
    # Chuẩn bị dữ liệu cho Smart Contract
    # Lưu ý: user_id (UUID) trong PG khác với địa chỉ ví (address) trong SC. 
    # API Node.js tự dùng ví của nó (Sender/Oracle) để ghi.
    sc_payload = {
        "title": data.title,
        "type": data.type,
        "institution": data.institution,
        "year": int(data.year),
        "metadataUri": metadata_uri # API cũ dùng image_url, khớp với metadataUri
    }

    try:
        # 1. BƯỚC CŨ: LƯU VÀO CƠ SỞ DỮ LIỆU PG (Ưu tiên)
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO profile_achievements (user_id, year, title, institution, type, image_url)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (str(user_id), data.year, data.title, data.institution, data.type, data.image_url)) 
            new_id = cur.fetchone()[0]
            conn.commit()
            print(f"✅ Đã ghi vào PostgreSQL thành công. ID: {new_id}")

        # 2. BƯỚC MỚI: GỌI API ĐỂ GHI VÀO SMART CONTRACT (Song song)
        try:
            # Gửi yêu cầu POST đến Server Node.js
            sc_response = requests.post(SMART_CONTRACT_API_URL, json=sc_payload)
            sc_response.raise_for_status() # Báo lỗi nếu mã trạng thái là 4xx hoặc 5xx

            # Lấy transaction hash từ phản hồi (Tùy chọn)
            sc_data = sc_response.json()
            tx_hash = sc_data.get("transactionHash", "N/A")
            print(f"✅ Đã gửi transaction Smart Contract thành công. Hash: {tx_hash}")

        except requests.exceptions.RequestException as sc_error:
            # Xử lý lỗi giao tiếp API hoặc lỗi do SC trả về
            # Rất quan trọng: Chúng ta ghi nhận lỗi nhưng KHÔNG rollback PostgreSQL, 
            # để không làm gián đoạn hệ thống cũ.
            print(f"❌ CẢNH BÁO: LỖI GHI VÀO SMART CONTRACT. Chi tiết: {sc_error}")
            # Có thể thêm logic ghi log lỗi SC vào bảng riêng nếu cần
            pass 

        # Trả về kết quả thành công dựa trên ID PG
        return SuccessOutput(success=True, id=str(new_id))
        
    except Exception as e:
        # Xử lý lỗi SQL (chỉ rollback khi lỗi ở bước PostgreSQL)
        if new_id is None: # Chỉ rollback nếu lỗi xảy ra trước khi commit PG
            conn.rollback() 
        
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm thành tựu vào PostgreSQL: {e}")
    finally:
        conn.close()

# # THÊM THÀNH TỰU/BẰNG CẤP (POST /api/profile/achievements)
# @app.post("/api/profile/achievements", response_model=SuccessOutput)
# def add_achievement(data: AchievementInput, user_id: uuid.UUID = Depends(get_current_user_id)):
#     conn = get_db_conn()
#     try:
#         with conn.cursor() as cur:
#             cur.execute("""
#                 INSERT INTO profile_achievements (user_id, year, title, institution, type, image_url)
#                 VALUES (%s, %s, %s, %s, %s, %s)
#                 RETURNING id;
#             """, (str(user_id), data.year, data.title, data.institution, data.type, data.image_url)) 
#             new_id = cur.fetchone()[0]
#             conn.commit()
#             return SuccessOutput(success=True, id=str(new_id))
#     except Exception as e:
#         conn.rollback()
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm thành tựu: {e}")
#     finally:
#         conn.close()

# ----------------------------------------------------------------------
#                             TÀI SẢN (ASSETS)
# ----------------------------------------------------------------------

# LẤY DANH SÁCH TÀI SẢN SỐ (GET /api/assets/digital)
@app.get("/api/assets/digital")
def get_digital_assets(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT name, level, account, private_key, type
                FROM user_assets
                WHERE user_id = %s
                ORDER BY level DESC, name ASC;
            """, (str(user_id),)) 
            results = cur.fetchall()
            columns = ['name', 'level', 'account', 'password', 'type']
            return [dict(zip(columns, row)) for row in results]
    finally:
        conn.close()

# THÊM TÀI SẢN SỐ (POST /api/assets/digital)
@app.post("/api/assets/digital", response_model=SuccessOutput)
def add_digital_asset(data: DigitalAssetInput, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO user_assets (user_id, name, level, account, private_key, type)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (str(user_id), data.name, data.level, data.account, data.private_key, data.type)) 
            new_id = cur.fetchone()[0]
            conn.commit()
            return SuccessOutput(success=True, id=str(new_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm tài sản số: {e}")
    finally:
        conn.close()

# ----------------------------------------------------------------------
#                             SỨC KHỎE (HEALTH)
# ----------------------------------------------------------------------

# LẤY LỘ TRÌNH SỨC KHỎE (GET /api/health/timeline)
@app.get("/api/health/timeline")
def get_health_timeline(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT TO_CHAR(date, 'YYYY-MM-DD') AS date, title, detail, heart_rate, location
                FROM health_timeline
                WHERE user_id = %s
                ORDER BY date DESC;
            """, (str(user_id),)) 
            results = cur.fetchall()
            columns = ['date', 'title', 'detail', 'heartRate', 'location']
            return [dict(zip(columns, row)) for row in results]
    finally:
        conn.close()

# THÊM SỰ KIỆN SỨC KHỎE (POST /api/health/timeline)
@app.post("/api/health/timeline", response_model=SuccessOutput)
def add_health_event(data: HealthTimelineInput, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO health_timeline (user_id, date, title, detail, location, heart_rate)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (str(user_id), data.date, data.title, data.detail, data.location, data.heart_rate)) 
            new_id = cur.fetchone()[0]
            conn.commit()
            return SuccessOutput(success=True, id=str(new_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm sự kiện sức khỏe: {e}")
    finally:
        conn.close()

@app.post("/api/health/reminder", response_model=SuccessOutput, summary="Thêm lịch và lời nhắc uống thuốc")
def add_medication_reminder(data: MedicationReminderInput, user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            # LƯU Ý: Cần có bảng health_reminders trong CSDL của bạn
            cur.execute("""
                INSERT INTO health_reminders (user_id, medication_name, dosage, start_date, end_date, frequency, time_of_day)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (str(user_id), data.medication_name, data.dosage, data.start_date, data.end_date, data.frequency, data.time_of_day)) 
            new_id = cur.fetchone()[0]
            conn.commit()
            return SuccessOutput(success=True, id=str(new_id))
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể thêm lịch uống thuốc: {e}")
    finally:
        conn.close()


# Sửa hàm get_medication_reminders
# ...
# LẤY DANH SÁCH LỊCH UỐNG THUỐC (GET /api/health/reminder)
@app.get("/api/health/reminder", response_model=List[MedicationReminderOutput], summary="Lấy danh sách các lời nhắc/lịch uống thuốc")
def get_medication_reminders(user_id: uuid.UUID = Depends(get_current_user_id)):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT medication_name, dosage, start_date, end_date, frequency, time_of_day
                FROM health_reminders
                WHERE user_id = %s
                ORDER BY time_of_day ASC, start_date DESC;
            """, (str(user_id),)) 
            results = cur.fetchall()
            
            # --- PHẦN SỬA ĐỔI ĐỂ FORMAT DỮ LIỆU ---
            formatted_results = []
            for row in results:
                # row là một tuple: (name, dosage, start_date, end_date, frequency, time_of_day)
                
                # Chuyển đổi datetime.date/time thành chuỗi (str)
                # Dùng str() cho date và time là cách đơn giản nhất
                medication_name = row[0]
                dosage = row[1]
                start_date = str(row[2]) 
                end_date = str(row[3]) if row[3] else None
                frequency = row[4]
                time_of_day = str(row[5]) 
                
                # Tạo dictionary output (giống như logic dict(zip(columns, row)))
                formatted_results.append({
                    'medicationName': medication_name,
                    'dosage': dosage,
                    'startDate': start_date,
                    'endDate': end_date,
                    'frequency': frequency,
                    'timeOfDay': time_of_day
                })
            
            return formatted_results # Trả về dữ liệu đã được format
            
    finally:
        conn.close()
        
# ----------------------------------------------------------------------
# HƯỚNG DẪN CHẠY 
# ----------------------------------------------------------------------

# Để chạy Demo này, bạn cần:
# 1. Chạy API /api/auth/login để lấy user_id.
# 2. Với mọi API cần đăng nhập, gửi Header: 'X-User-ID': '<UUID_lấy_được_từ_login>'
# Chạy server bằng lệnh: uvicorn <tên_file>:app --reload