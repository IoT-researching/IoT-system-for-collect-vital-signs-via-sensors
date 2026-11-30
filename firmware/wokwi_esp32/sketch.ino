#include <WiFi.h>
#include <Arduino.h>
#include <math.h>

// ===== Cấu hình ca kiểm thử =====
const int FS = 100;                 // 100 mẫu/giây
const int DURATION_SECONDS = 4;
const int N = FS * DURATION_SECONDS; // 400 mẫu

const float TARGET_HR = 75.0;       // Thử lần lượt 60, 75, 90
const float NOISE_LEVEL = 0.0;      // Thử 0 hoặc 250
const bool NO_FINGER = false;       // true = mô phỏng không có ngón tay

// Wi-Fi configuration for Wokwi
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASSWORD = "";

const unsigned long WIFI_TIMEOUT = 10000;

bool lastWifiConnected = false;
bool wifiStateInitialized = false;

bool connectWifi();

uint32_t redData[N];
uint32_t irData[N];

// ===== THONG TIN BAN TIN JSON =====
const char* SCHEMA_VERSION = "1.0";
const char* DEVICE_ID = "esp32_tv2";

char bootId[9];             // 8 ký tự hex + ký tự kết thúc
uint32_t sequence = 1;      // Số thứ tự bản tin

void generateBootId() {
  uint32_t randomValue = esp_random();

  snprintf(
    bootId,
    sizeof(bootId),
    "%08lX",
    (unsigned long)randomValue
  );
}

// ===== KIỂM TRA DỮ LIỆU PPG =====
bool validatePpgData(
  int fs,
  int sampleCount,
  const uint32_t red[],
  int redLength,
  const uint32_t ir[],
  int irLength
) {
  // Kiểm tra tần số lấy mẫu
  if (fs != 100) {
    Serial.println("[VALIDATE ERROR] fs must be 100");
    return false;
  }

  // Kiểm tra số lượng mẫu
  if (sampleCount != 400) {
    Serial.println("[VALIDATE ERROR] sample_count must be 400");
    return false;
  }

  // Kiểm tra con trỏ dữ liệu
  if (red == nullptr || ir == nullptr) {
    Serial.println("[VALIDATE ERROR] RED/IR is null");
    return false;
  }

  // Kiểm tra độ dài hai kênh
  if (redLength != sampleCount || irLength != sampleCount) {
    Serial.println("[VALIDATE ERROR] RED/IR length mismatch");
    return false;
  }

  // uint32_t chỉ lưu số nguyên không âm,
  // phù hợp với điều kiện minimum = 0 trong JSON Schema.

  Serial.println("[VALIDATE] Data is valid");
  return true;
}

void generateSignal() {
  const float pi = 3.14159265;
  const float frequency = TARGET_HR / 60.0;

  for (int i = 0; i < N; i++) {
    float t = (float)i / FS;

    if (NO_FINGER) {
      // Mức nền thấp, không có tín hiệu mạch rõ ràng
      redData[i] = (uint32_t)(4500 + random(-100, 101));
      irData[i]  = (uint32_t)(5000 + random(-100, 101));
    } else {
      float pulse =
        sin(2 * pi * frequency * t) +
        0.3 * sin(4 * pi * frequency * t);

      float red = 95000 + 600 * pulse;
      float ir  = 100000 + 1500 * pulse;

      if (NOISE_LEVEL > 0) {
        float noiseRed = random(-1000, 1001) / 1000.0 * NOISE_LEVEL;
        float noiseIR  = random(-1000, 1001) / 1000.0 * NOISE_LEVEL;
        red += noiseRed;
        ir  += noiseIR;
      }

      redData[i] = (uint32_t)red;
      irData[i]  = (uint32_t)ir;
    }

    delay(1000 / FS); // mô phỏng lấy mẫu 100 Hz
  }
}

void printArray(const char* name, uint32_t data[], int length) {
  Serial.printf("\"%s\":[", name);

  for (int i = 0; i < length; i++) {
    Serial.print(data[i]);

    if (i < length - 1) {
      Serial.print(",");
    }
  }

  Serial.print("]");
}


void printJson() {
  Serial.print("{");

  // Thông tin phiên bản và thiết bị
  Serial.print("\"schema_version\":\"");
  Serial.print(SCHEMA_VERSION);
  Serial.print("\",");

  Serial.print("\"device_id\":\"");
  Serial.print(DEVICE_ID);
  Serial.print("\",");

  Serial.print("\"boot_id\":\"");
  Serial.print(bootId);
  Serial.print("\",");

  Serial.print("\"sequence\":");
  Serial.print(sequence);
  Serial.print(",");

  Serial.print("\"uptime_ms\":");
  Serial.print(millis());
  Serial.print(",");

  // Thông tin ca kiểm thử
  Serial.print("\"case\":\"");

  if (NO_FINGER) {
    Serial.print("No Finger");
  } else if (NOISE_LEVEL > 0) {
    Serial.print("Noisy ");
    Serial.print(TARGET_HR, 0);
    Serial.print(" bpm");
  } else {
    Serial.print("Clean ");
    Serial.print(TARGET_HR, 0);
    Serial.print(" bpm");
  }

  Serial.print("\",");

  // Thông tin lấy mẫu
  Serial.print("\"fs\":");
  Serial.print(FS);
  Serial.print(",");

  Serial.print("\"sample_count\":");
  Serial.print(N);
  Serial.print(",");

  // Hai kênh RED và IR
  printArray("red", redData, N);
  Serial.print(",");
  printArray("ir", irData, N);

  Serial.println("}");
}


void setup() {
  Serial.begin(115200);

  connectWifi();

  randomSeed(analogRead(0));
  generateBootId();

  Serial.println("TV2 ESP32 PPG simulator started");

  generateSignal();

  // Kiểm tra dữ liệu trước khi tạo JSON
  bool valid = validatePpgData(
    FS,
    N,
    redData,
    N,
    irData,
    N
  );

  if (!valid) {
    Serial.println("[ERROR] Cannot serialize invalid data");
    return;
  }

  Serial.println("JSON_BEGIN");
  printJson();
  Serial.println("JSON_END");
  }

bool connectWifi() {
    Serial.println("[WIFI] Connecting...");

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD, 6);

    unsigned long startTime = millis();

    while (WiFi.status() != WL_CONNECTED &&
           millis() - startTime < WIFI_TIMEOUT) {
        Serial.print(".");
        delay(250);
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println();
        Serial.println("[WIFI] Connected");
        Serial.print("[WIFI] IP: ");
        Serial.println(WiFi.localIP());

        return true;
    }

    Serial.println();
    Serial.println("[WIFI] Connection timeout");
    Serial.println("[WIFI] Continue without network");

    return false;
}

void monitorWifiState() {
    bool currentState = (WiFi.status() == WL_CONNECTED);

    if (!wifiStateInitialized || currentState != lastWifiConnected) {
        if (currentState) {
            Serial.println("[WIFI] Status: CONNECTED");
            Serial.print("[WIFI] IP: ");
            Serial.println(WiFi.localIP());
        } else {
            Serial.println("[WIFI] Status: DISCONNECTED");
        }

        lastWifiConnected = currentState;
        wifiStateInitialized = true;
    }
}

void loop() {
  monitorWifiState();
  delay(100);
}