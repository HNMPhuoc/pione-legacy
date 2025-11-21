-- 1. Bảng Người dùng (Users) - Dùng private_key/access_code thay cho mật khẩu đã hash
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username VARCHAR(255) UNIQUE NOT NULL,
    private_key VARCHAR(255) NOT NULL, -- TRƯỜNG NÀY ĐANG LƯU TEXT THUẦN TÚY (PLAIN TEXT)
    full_name VARCHAR(255),
    avatar_url TEXT DEFAULT 'default_avatar.png',
    bio TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. Bảng Lộ trình Di sản (Legacy Timeline)
CREATE TABLE profile_legacy (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    year VARCHAR(10) NOT NULL,
    title VARCHAR(255) NOT NULL,
    detail TEXT,
    location VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. Bảng Thành tựu/Bằng cấp (Achievements/Certificates)
CREATE TABLE profile_achievements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    year VARCHAR(10) NOT NULL,
    title VARCHAR(255) NOT NULL,
    type VARCHAR(100),
    institution VARCHAR(255),
    image_url TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. Bảng Tài sản Số (Digital Assets) - Dùng private_key không mã hóa
CREATE TYPE asset_type AS ENUM ('Crypto', 'Game', 'Social', 'Dev');
CREATE TABLE user_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    level INT NOT NULL,
    account VARCHAR(255) NOT NULL,
    private_key TEXT NOT NULL, -- LƯU PRIVATE KEY (KHÓA RIÊNG TƯ) CỦA TÀI SẢN SỐ (PLAIN TEXT)
    type asset_type NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT level_check CHECK (level >= 1 AND level <= 5)
);

-- 5. Bảng Lộ trình Sức khỏe (Health Timeline)
CREATE TABLE health_timeline (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    title VARCHAR(255) NOT NULL,
    detail TEXT,
    heart_rate INT,
    location VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 6. Bảng Quản lý AI Avatar (AI Avatar Management)
CREATE TABLE ai_avatar (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status VARCHAR(50) DEFAULT 'Data Collection' NOT NULL,
    model_version VARCHAR(50) DEFAULT '1.0',
    model_weights_url TEXT,
    last_trained TIMESTAMP WITH TIME ZONE,
    personality_summary TEXT,
    voice_description TEXT,
    custom_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 7. Bảng Dữ liệu Thu thập cho AI Avatar (AI Data Collection)
CREATE TABLE ai_data_collection (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    data_type VARCHAR(100) NOT NULL,
    source_url TEXT NOT NULL,
    description TEXT,
    collection_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Thêm bảng health_reminders
CREATE TABLE health_reminders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    medication_name VARCHAR(255) NOT NULL,
    dosage VARCHAR(100),
    frequency VARCHAR(50) NOT NULL,
    time_of_day TIME NOT NULL,  -- Sử dụng kiểu TIME để lưu giờ nhắc nhở
    start_date DATE NOT NULL,
    end_date DATE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);