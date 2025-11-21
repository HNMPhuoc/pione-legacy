#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h> // Thư viện tạo Server
#include <ArduinoJson.h>
#include <ESP32Servo.h>

// --- Thư viện Âm thanh (Giữ nguyên) ---
#include "AudioFileSourceHTTPStream.h"
#include "AudioFileSourceBuffer.h"
#include "AudioGeneratorMP3.h"
#include "AudioOutputI2S.h"
#include "AudioOutputMixer.h"

// ================= CẤU HÌNH =================
const char* ssid = "TEN_WIFI_CUA_BAN";
const char* password = "MAT_KHAU_WIFI";

#define SERVO_PIN 13
#define TOUCH_PIN 4

// Cấu hình chân I2S cho Loa (MAX98357A)
#define I2S_LRC   25
#define I2S_BCLK  26
#define I2S_DIN   27

// ================= BIẾN TOÀN CỤC =================
WebServer server(80); // Khởi tạo Server tại Port 80
Servo myServo;

// Các biến âm thanh
AudioGeneratorMP3 *mp3;
AudioFileSourceHTTPStream *file;
AudioFileSourceBuffer *buff;
AudioOutputI2S *out;

// Góc quay (0 độ là nghỉ, 45 độ mỗi ô)
const int angles[] = {0, 45, 90, 135, 180, 225, 270, 315};

// Trạng thái
bool isWaitingForTouch = false;
bool triggerAction = false; // Cờ báo hiệu có lệnh mới
String currentPillName = "";
int currentAngle = 0;

const unsigned long resetDelay = 10000; // 10 giây

// ================= HÀM HỖ TRỢ =================

void speakText(String text) {
  if (mp3 && mp3->isRunning()) mp3->stop();
  String url = "http://translate.google.com/translate_tts?ie=UTF-8&tl=vi&client=tw-ob&q=" + text;
  url.replace(" ", "%20");

  file = new AudioFileSourceHTTPStream(url.c_str());
  buff = new AudioFileSourceBuffer(file, 2048);
  out = new AudioOutputI2S();
  out->SetPinout(I2S_BCLK, I2S_LRC, I2S_DIN);
  mp3 = new AudioGeneratorMP3();
  mp3->begin(buff, out);
  
  Serial.println("TTS Speaking: " + text);
  while(mp3->isRunning()) {
    if (!mp3->loop()) mp3->stop();
  }
  delete mp3; mp3 = NULL;
  delete buff; buff = NULL;
  delete file; file = NULL;
  delete out; out = NULL;
}

void rotateBox(int angle) {
  Serial.printf("Servo xoay góc: %d\n", angle);
  myServo.write(angle);
  delay(1000); 
}

void resetBox() {
  Serial.println("Reset về 0 độ (Đóng hộp)");
  myServo.write(0);
  isWaitingForTouch = false;
}

// Mapping tên thuốc -> Góc xoay
// Thuốc A -> Thứ 2 -> Góc 45
int getAngleFromPillName(String name) {
  // Bạn nói: A B C D E H G cho T2->CN
  // Logic này map tên thuốc "Thuốc A" -> tìm chữ cái A
  
  if (name.indexOf("A") >= 0) return angles[1]; // Thứ 2
  if (name.indexOf("B") >= 0) return angles[2]; // Thứ 3
  if (name.indexOf("C") >= 0) return angles[3]; // Thứ 4
  if (name.indexOf("D") >= 0) return angles[4]; // Thứ 5
  if (name.indexOf("E") >= 0) return angles[5]; // Thứ 6
  if (name.indexOf("H") >= 0) return angles[6]; // Thứ 7 (Lưu ý H)
  if (name.indexOf("G") >= 0) return angles[7]; // CN
  return 0; // Không tìm thấy hoặc mặc định
}

// ================= API HANDLER (XỬ LÝ KHI CÓ REQUEST ĐẾN) =================

void handleOpenBox() {
  // 1. Kiểm tra dữ liệu gửi đến
  if (!server.hasArg("plain")) {
    server.send(400, "application/json", "{\"error\":\"Body is missing\"}");
    return;
  }

  String body = server.arg("plain");
  Serial.println("Nhan duoc lenh API: " + body);

  // 2. Parse JSON
  DynamicJsonDocument doc(1024);
  DeserializationError error = deserializeJson(doc, body);

  if (error) {
    server.send(400, "application/json", "{\"error\":\"Invalid JSON\"}");
    return;
  }

  String output = doc["output"];
  String pillName = doc["Name"];

  // 3. Kiểm tra logic
  if (output == "đang mở hộp thuốc") {
    // Xác định góc quay dựa trên tên thuốc
    currentAngle = getAngleFromPillName(pillName);
    currentPillName = pillName;
    
    // Bật cờ để loop() xử lý (để trả response ngay lập tức cho server gọi đỡ chờ)
    triggerAction = true;

    // Gửi phản hồi OK về cho Backend
    server.send(200, "application/json", "{\"status\":\"success\",\"message\":\"Opening box for " + pillName + "\"}");
  } else {
    server.send(400, "application/json", "{\"error\":\"Wrong command\"}");
  }
}

void handleNotFound() {
  server.send(404, "text/plain", "Not found");
}

// ================= SETUP =================
void setup() {
  Serial.begin(115200);
  
  // Servo & Touch
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  pinMode(TOUCH_PIN, INPUT);

  // WiFi
  WiFi.begin(ssid, password);
  Serial.print("Dang ket noi WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nConnected!");
  
  // IN ĐỊA CHỈ IP RA MONITOR ĐỂ BẠN GỌI VÀO
  Serial.print("DIA CHI IP CUA ESP32: ");
  Serial.println(WiFi.localIP());

  // Cấu hình API Endpoint
  // Khi gọi POST http://<IP>/open-box
  server.on("/open-box", HTTP_POST, handleOpenBox);
  server.onNotFound(handleNotFound);
  
  server.begin();
  Serial.println("HTTP Server da khoi dong!");

  speakText("Hệ thống đã kết nối mạng.");
}

// ================= LOOP =================
void loop() {
  // Luôn lắng nghe các request gửi đến
  server.handleClient();

  // Nếu nhận được lệnh hợp lệ từ API (Cờ triggerAction bật lên)
  if (triggerAction) {
    triggerAction = false; // Reset cờ
    
    // 1. Xoay hộp thuốc
    rotateBox(currentAngle);

    // 2. Nói thông báo
    String msg = "Đã mở hộp cho " + currentPillName + ". Mời bạn uống thuốc.";
    speakText(msg);

    // 3. Chuyển sang chế độ chờ chạm
    isWaitingForTouch = true;
  }

  // Logic cảm biến chạm (Reset sau 10s khi chạm)
  if (isWaitingForTouch) {
    if (digitalRead(TOUCH_PIN) == HIGH) {
      Serial.println("Phat hien cham! Dong hop sau 10s...");
      speakText("Cảm ơn. Hộp thuốc sẽ đóng lại.");
      
      delay(resetDelay); // Chờ 10s
      resetBox();
    }
  }
}