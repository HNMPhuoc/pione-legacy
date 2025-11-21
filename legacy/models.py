from pydantic import BaseModel, Field
from typing import List, Optional
from typing import Literal # Thêm import này nếu chưa có
# --- Định nghĩa cho Input (POST Body) ---

class LegacyInput(BaseModel):
    year: str = Field(..., max_length=10)
    title: str = Field(..., max_length=255)
    detail: Optional[str] = None
    location: Optional[str] = None

class AchievementInput(BaseModel):
    year: str = Field(..., max_length=10)
    title: str = Field(..., max_length=255)
    institution: Optional[str] = None
    image_url: Optional[str] = Field(None, alias="imageUrl")
    # 'type' không có trong input của bạn, nhưng cần thiết cho DB. Có thể thêm vào hoặc xử lý mặc định.
    type: Optional[str] = "Certificate" 

class DigitalAssetInput(BaseModel):
    name: str = Field(..., max_length=255)
    level: int = Field(..., ge=1, le=5)
    account: str = Field(..., max_length=255)
    private_key: str = Field(..., alias="private_key") # Tương ứng với private_key trong DB (plain text)
    type: str # 'Crypto', 'Game', 'Social', 'Dev'

class HealthTimelineInput(BaseModel):
    date: str # Sẽ chuyển đổi thành Date object
    title: str = Field(..., max_length=255)
    detail: Optional[str] = None
    location: Optional[str] = None
    heart_rate: Optional[int] = Field(None, alias="heartRate")

# --- Định nghĩa cho Output (GET Response) ---

class SuccessOutput(BaseModel):
    success: bool
    id: Optional[str] = None

class LegacyOutput(BaseModel):
    year: str
    title: str
    detail: Optional[str]
    location: Optional[str]

class AchievementOutput(BaseModel):
    year: str
    title: str
    type: Optional[str]
    institution: Optional[str]
    image: Optional[str] # Tương ứng với image_url




class UserCreate(BaseModel):
    # Dùng 'username' để lưu địa chỉ ví
    username: str = Field(..., max_length=255, description="Địa chỉ Ví (Wallet Address)") 
    private_key: str = Field(..., max_length=255, description="Private Key/Mã truy cập")
    full_name: Optional[str] = None

class LoginInput(BaseModel):
    username: str = Field(..., description="Địa chỉ Ví (Wallet Address)")
    private_key: str = Field(..., description="Private Key/Mã truy cập")

class LoginOutput(BaseModel):
    success: bool
    user_id: str
    token: str = "your_jwt_token_here" # Giả định trả về Token JWT

# --- Định nghĩa cho API Profile/Avatar (Module 4/5) ---

class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None

class AIAvatarUpdate(BaseModel):
    personality_summary: Optional[str] = None
    voice_description: Optional[str] = None
    custom_message: Optional[str] = None

class AIAvatarOutput(BaseModel):
    status: str
    model_version: str = Field(..., alias="modelVersion")
    personality_summary: Optional[str] = Field(None, alias="personalitySummary")
    voice_description: Optional[str] = Field(None, alias="voiceDescription")
    custom_message: Optional[str] = Field(None, alias="customMessage")

class MedicationReminderInput(BaseModel):
    medication_name: str = Field(..., description="Tên thuốc/Liều thuốc")
    dosage: str = Field(..., description="Liều lượng (ví dụ: 1 viên, 5ml)")
    frequency: str = Field(..., description="Tần suất (ví dụ: Daily, Twice a day, M-W-F)")
    time_of_day: str = Field(..., description="Thời gian nhắc nhở (ví dụ: 08:00, 20:30, định dạng HH:MM)")
    start_date: str = Field(..., description="Ngày bắt đầu (YYYY-MM-DD)")
    end_date: Optional[str] = Field(None, description="Ngày kết thúc (YYYY-MM-DD), nếu có")

# Bạn có thể thêm một Output Model nếu cần thiết, ví dụ:
class MedicationReminderOutput(BaseModel):
    medication_name: str = Field(..., alias="medicationName")
    dosage: str
    frequency: str
    time_of_day: str = Field(..., alias="timeOfDay")
    start_date: str = Field(..., alias="startDate")
    end_date: Optional[str] = Field(None, alias="endDate")