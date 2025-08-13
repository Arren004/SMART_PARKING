#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>

#define SS_PIN        22     // Chân SS của RFID
#define RST_PIN       5      // Chân RST của RFID
#define SERVO_PIN     21     // Servo barrier
#define PIN_BUZZER    15     // Buzzer

const char* ssid = "TP-LINK_B328";             // WiFi
const char* password = "07396458";
const char* SERVER = "http://192.168.0.104:5000";  // Địa chỉ server Flask

MFRC522 rfid(SS_PIN, RST_PIN);
Servo barrier;

void beepBuzzer(int duration_ms = 100);

void setup() {
  Serial.begin(115200);
  SPI.begin();
  rfid.PCD_Init();

  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  WiFi.begin(ssid, password);
  Serial.print("🔌 Kết nối WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\n✅ WiFi đã kết nối");

  barrier.attach(SERVO_PIN);
  barrier.write(90);  // Đóng barrier ban đầu
}

void loop() {
  // Nếu có thẻ mới và đọc được
  if (rfid.PICC_IsNewCardPresent() && rfid.PICC_ReadCardSerial()) {
    String uid = "";
    for (byte i = 0; i < rfid.uid.size; i++) {
      uid += String(rfid.uid.uidByte[i], HEX);
    }
    uid.toUpperCase();  // CHUẨN HÓA UID thành chữ IN HOA

    Serial.println("📨 UID quét: " + uid);
    beepBuzzer();  // Báo hiệu đã quét

    if (WiFi.status() == WL_CONNECTED) {
      HTTPClient http;

      // Gửi UID lên server
      http.begin(String(SERVER) + "/entry");
      http.addHeader("Content-Type", "application/json");
      String json = "{\"uid\":\"" + uid + "\"}";
      http.POST(json);
      http.end();

      delay(3000);  // Chờ server xử lý ảnh biển số

      // Hỏi lệnh mở barrier nhiều lần
      bool opened = false;
      for (int i = 0; i < 10; i++) {
        http.begin(String(SERVER) + "/get_command?uid=" + uid);
        int res = http.GET();
        if (res == 200) {
          String cmd = http.getString();
          Serial.println("📥 Lệnh nhận: " + cmd);
          if (cmd == "open") {
            openBarrier();
            beepBuzzer(200);  // Buzzer kêu dài khi mở barrier
            opened = true;
            break;
          }
        }
        http.end();
        delay(3000);  // Đợi 300ms trước khi thử lại
      }

      if (!opened) {
        Serial.println("❌ Không nhận được lệnh mở barrier");
        // Kêu 2 tiếng ngắn để báo lỗi
        beepBuzzer(100); delay(100); beepBuzzer(100);
      }
    }

    delay(1000);  // Chống spam

    // Reset trạng thái thẻ
    rfid.PICC_HaltA();
    rfid.PCD_StopCrypto1();
  }
}

// Hàm mở barrier trong 3 giây
void openBarrier() {
  Serial.println("🟢 Mở barrier vào");
  barrier.write(180);
  delay(3000);
  barrier.write(90);
}

// Hàm buzzer kêu
void beepBuzzer(int duration_ms) {
  digitalWrite(PIN_BUZZER, HIGH);
  delay(duration_ms);
  digitalWrite(PIN_BUZZER, LOW);
}
