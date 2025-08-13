#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>

#define SS_PIN 22
#define RST_PIN 5
#define SERVO_PIN 21
#define PIN_BUZZER 15
#define PIN_BT 13

const char* ssid = "TP-LINK_B328";
const char* password = "07396458";
const char* SERVER = "http://192.168.0.108:5000";

MFRC522 rfid(SS_PIN, RST_PIN);
Servo barrier;

String lastUID = "";
bool canScan = true;
unsigned long lastReadTime = 0;

void beepBuzzer(int duration_ms = 100);
void beepError();
void openBarrier();
bool ensureWiFi();

void setup() {
  Serial.begin(115200);
  SPI.begin();
  rfid.PCD_Init();

  pinMode(PIN_BT, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  ensureWiFi();

  barrier.attach(SERVO_PIN);
  barrier.write(0); // Barrier closed
  Serial.println("🔧 Hệ thống khởi động, barrier đóng");
}

void loop() {
  // Handle button press
  if (digitalRead(PIN_BT) == LOW) {
    Serial.println("🔘 Nút nhấn được nhấn");
    openBarrier();
    delay(1000); // Debounce
  }

  // Handle RFID
  if (!rfid.PICC_IsNewCardPresent()) {
    canScan = true;
    return;
  }

  if (canScan && rfid.PICC_Rea  dCardSerial()) {
    String uid = "";
    for (byte i = 0; i < rfid.uid.size; i++) {
      uid += String(rfid.uid.uidByte[i], HEX);
    }
    uid.toUpperCase();

    if (uid == lastUID && millis() - lastReadTime < 5000) {
      Serial.println("⚠️ UID đã quét gần đây, bỏ qua");
      beepError();
      return;
    }

    lastUID = uid;
    lastReadTime = millis();
    Serial.println("📨 UID quét: " + uid);
    beepBuzzer();

    if (ensureWiFi()) {
      HTTPClient http;

      // Send exit request
      http.begin(String(SERVER) + "/request_exit");
      http.addHeader("Content-Type", "application/json");
      String json = "{\"uid\":\"" + uid + "\"}";
      int httpCode = http.POST(json);

      if (httpCode == 200) {
        Serial.println("✅ Gửi yêu cầu ra thành công");
      } else {
        Serial.println("❌ Lỗi gửi yêu cầu ra, mã HTTP: " + String(httpCode));
        beepError();
        delay(1000);
        http.end();
        return;
      }
      http.end();

      // Check command with more retries
      bool commandReceived = false;
      for (int i = 0; i < 10; i++) { // Increase to 10 retries
        http.begin(String(SERVER) + "/get_command?uid=" + uid);
        httpCode = http.GET();
        if (httpCode == 200) {
          String cmd = http.getString();
          Serial.println("📥 Lệnh nhận (lần " + String(i + 1) + "): " + cmd);
          if (cmd == "open") {
            openBarrier();
            beepBuzzer(200);
            commandReceived = true;
            break;
          } else if (cmd == "none") {
            Serial.println("⚠️ Chưa có lệnh, tiếp tục chờ...");
          } else {
            Serial.println("❌ Lệnh không hợp lệ: " + cmd);
            beepError();
          }
} else {
          Serial.println("❌ Lỗi kiểm tra lệnh, mã HTTP: " + String(httpCode));
          beepError();
        }
        http.end();
        delay(3000); // Increase delay to 3 seconds
      }

      if (!commandReceived) {
        Serial.println("❌ Không nhận được lệnh mở barrier sau 10 lần thử, vui lòng quét lại thẻ");
        beepError();
      }
    } else {
      Serial.println("❌ Mất kết nối WiFi");
      beepError();
    }

    delay(1000);
    rfid.PICC_HaltA();
    rfid.PCD_StopCrypto1();
    canScan = false;
  }
}

bool ensureWiFi() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.print("🔌 Kết nối lại WiFi...");
    WiFi.begin(ssid, password);
    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 10) {
      delay(500);
      Serial.print(".");
      attempts++;
    }
    if (WiFi.status() == WL_CONNECTED) {
      Serial.println("\n✅ WiFi đã kết nối lại");
      return true;
    } else {
      Serial.println("\n❌ Không thể kết nối WiFi");
      return false;
    }
  }
  return true;
}

void openBarrier() {
  Serial.println("🟢 Mở barrier ra");
  barrier.write(90);
  delay(5000);
  barrier.write(0);
}

void beepBuzzer(int duration_ms) {
  digitalWrite(PIN_BUZZER, HIGH);
  delay(duration_ms);
  digitalWrite(PIN_BUZZER, LOW);
}

void beepError() {
  digitalWrite(PIN_BUZZER, HIGH);
  delay(100);
  digitalWrite(PIN_BUZZER, LOW);
  delay(100);
  digitalWrite(PIN_BUZZER, HIGH);
  delay(100);
  digitalWrite(PIN_BUZZER, LOW);
}