/*
  BuildPulse FF-180 Firmware (Milestone F3 — Contract v1 JSON over Serial + MQTT)
  Board: ESP32 DevKit V1 (esp32:esp32:esp32doit-devkit-v1)

  Ported from BuildPulse_FF180_Final_Integrated_Code.ino with:
    - Contract v1 JSON telemetry printed on Serial (115200 baud) every 2.5 s
      (1.0 s in earthquake mode), matching contract/schema.json.
    - Non-blocking Wi-Fi + NTP + MQTT (PubSubClient) when secrets.h is present;
      gracefully streams valid contract JSON over Serial even if offline.
    - Honest sensor health flags: MPU6050 is probed on I2C (21/22) and marked
      ok.mpu=false with null fields when absent; piezo stays ok.piezo=false
      with null fields unless ENABLE_PIEZO is explicitly enabled after protection
      is confirmed.
*/

#include <Arduino.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <Wire.h>
#include <math.h>
#include <time.h>

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #define WIFI_SSID        ""
  #define WIFI_PASSWORD    ""
  #define MQTT_BROKER_IP   ""
  #define MQTT_BROKER_PORT 1883
#endif

// ---------------- IDENTITY & VERSION ----------------
static const char* NODE_ID = "pillar1";
static const char* FW_VERSION = "0.1.0";

// ---------------- HARDWARE FEATURE FLAGS ----------------
// Set ENABLE_PIEZO to true only after electrical protection is installed.
#define ENABLE_PIEZO true
#define ENABLE_MQ2   true

// ---------------- SENSOR PINS ----------------
static const int RAIN_PIN  = 33;  // Rain module AO
static const int DHT_PIN   = 4;   // DHT22 DATA
static const int SOIL_PIN  = 32;  // Soil module AO
static const int WATER_PIN = 36;  // Water level signal (VP / GPIO36)
static const int MQ2_PIN   = 34;  // MQ-2 AO through voltage divider only
static const int PIEZO_PIN = 35;  // Piezo analog pin (when ENABLE_PIEZO=true)
static const int I2C_SDA   = 21;  // MPU6050 SDA
static const int I2C_SCL   = 22;  // MPU6050 SCL

// ---------------- OUTPUT PINS ----------------
static const int LASER_PIN  = 18;
static const int RED_PIN    = 23;
static const int GREEN_PIN  = 19;
static const int BLUE_PIN   = 13;
static const int BUZZER_PIN = 14;

// ---------------- MQTT TOPICS ----------------
static const char* TOPIC_TELEMETRY = "buildpulse/pillar1/telemetry";
static const char* TOPIC_STATUS    = "buildpulse/pillar1/status";
static const char* TOPIC_CMD       = "buildpulse/pillar1/cmd";
static const char* TOPIC_ACK       = "buildpulse/pillar1/ack";

// ---------------- PROVISIONAL FAIL-SAFE THRESHOLDS ----------------
// Uncalibrated starting placeholders; never disable fail-safe via commands.
static const int   RAIN_WET_THRESHOLD       = 2000;
static const int   WATER_PRESENT_THRESHOLD  = 1000;
static const int   MQ2_RAW_ALARM_THRESHOLD  = 3500;
static const float TEMPERATURE_ALARM_C      = 40.0f;
static const unsigned long MQ2_STARTUP_WAIT_MS      = 120000UL;
static const unsigned long NORMAL_INTERVAL_MS       = 2500UL;
static const unsigned long EARTHQUAKE_INTERVAL_MS   = 1000UL;
static const unsigned long MQTT_RETRY_INTERVAL_MS   = 5000UL;

DHT dht(DHT_PIN, DHT22);
Preferences prefs;
WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

// ---------------- RUNTIME STATE ----------------
static uint32_t seqCounter = 0;
static uint32_t bootCount  = 0;
static unsigned long bootMillis = 0;
static unsigned long lastSampleMillis = 0;
static unsigned long lastMqttAttemptMillis = 0;
static unsigned long buzzerTestUntilMillis = 0;

static bool mpuPresent = false;
static uint8_t mpuAddr = 0x68;
static bool laserEnabled = true;
static String deviceMode = "normal";
static int piezoPeakWindow = 0;
static int piezoBurstsWindow = 0;
static bool piezoAboveThresh = false;
static unsigned long lastPiezoSampleMillis = 0;
static const int PIEZO_BURST_THRESHOLD = 400;

// Command id deduplication cache (last 8 ids per contract/topics.md)
static const int CMD_CACHE_SIZE = 8;
static String seenCmdIds[CMD_CACHE_SIZE];
static String seenCmdAcks[CMD_CACHE_SIZE];
static int seenCmdIdx = 0;

int readMedian16(int pin) {
  int buf[16];
  for (int i = 0; i < 16; i++) {
    buf[i] = analogRead(pin);
    delayMicroseconds(200);
  }
  for (int i = 1; i < 16; i++) {
    int key = buf[i];
    int j = i - 1;
    while (j >= 0 && buf[j] > key) {
      buf[j + 1] = buf[j];
      j--;
    }
    buf[j + 1] = key;
  }
  int med = (buf[7] + buf[8]) / 2;
  if (med < 0) med = 0;
  if (med > 4095) med = 4095;
  return med;
}

void setRGB(bool red, bool green, bool blue) {
  digitalWrite(RED_PIN,   red   ? HIGH : LOW);
  digitalWrite(GREEN_PIN, green ? HIGH : LOW);
  digitalWrite(BLUE_PIN,  blue  ? HIGH : LOW);
}

bool probeMpu() {
  Wire.begin(I2C_SDA, I2C_SCL);
  const uint8_t candidates[2] = {0x68, 0x69};
  for (int i = 0; i < 2; i++) {
    uint8_t addr = candidates[i];
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      // Wake MPU6050
      Wire.beginTransmission(addr);
      Wire.write(0x6B);
      Wire.write(0x00);
      Wire.endTransmission(true);
      delay(20);

      Wire.beginTransmission(addr);
      Wire.write(0x75);
      if (Wire.endTransmission(false) == 0 && Wire.requestFrom((int)addr, 1, true) == 1) {
        uint8_t who = Wire.read();
        if (who == 0x68 || who == 0x70 || who == 0x71 || who == 0x72 || who == 0x98) {
          mpuAddr = addr;
          return true;
        }
      }
    }
  }
  return false;
}

bool readMpuSample(float& tiltX, float& tiltY, float& vibG) {
  if (!mpuPresent) return false;
  Wire.beginTransmission(mpuAddr);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)mpuAddr, 6, true) != 6) return false;

  int16_t rawX = (int16_t)((Wire.read() << 8) | Wire.read());
  int16_t rawY = (int16_t)((Wire.read() << 8) | Wire.read());
  int16_t rawZ = (int16_t)((Wire.read() << 8) | Wire.read());

  float ax = rawX / 16384.0f;
  float ay = rawY / 16384.0f;
  float az = rawZ / 16384.0f;

  tiltX = atan2f(ay, sqrtf(ax * ax + az * az)) * 180.0f / (float)M_PI;
  tiltY = atan2f(-ax, sqrtf(ay * ay + az * az)) * 180.0f / (float)M_PI;
  if (tiltX < -90.0f) tiltX = -90.0f;
  if (tiltX >  90.0f) tiltX =  90.0f;
  if (tiltY < -90.0f) tiltY = -90.0f;
  if (tiltY >  90.0f) tiltY =  90.0f;

  float mag = sqrtf(ax * ax + ay * ay + az * az);
  vibG = fabsf(mag - 1.0f);
  if (vibG < 0.0f) vibG = 0.0f;
  if (vibG > 20.0f) vibG = 20.0f;
  return true;
}

uint64_t getEpochSeconds() {
  time_t nowSec = time(nullptr);
  if (nowSec >= 1700000000L) {
    return (uint64_t)nowSec;
  }
  return 0ULL;
}

void recordCmdAck(const String& id, const String& ackJson) {
  seenCmdIds[seenCmdIdx] = id;
  seenCmdAcks[seenCmdIdx] = ackJson;
  seenCmdIdx = (seenCmdIdx + 1) % CMD_CACHE_SIZE;
}

int findSeenCmd(const String& id) {
  for (int i = 0; i < CMD_CACHE_SIZE; i++) {
    if (seenCmdIds[i].length() > 0 && seenCmdIds[i] == id) {
      return i;
    }
  }
  return -1;
}

void handleMqttMessage(char* topic, byte* payload, unsigned int length) {
  if (String(topic) != TOPIC_CMD) return;

  JsonDocument cmdDoc;
  DeserializationError err = deserializeJson(cmdDoc, payload, length);
  if (err) return;

  const char* idRaw = cmdDoc["id"];
  const char* cmdRaw = cmdDoc["cmd"];
  if (!idRaw || !cmdRaw) return;

  String id = String(idRaw);
  int cachedIdx = findSeenCmd(id);
  if (cachedIdx >= 0) {
    mqttClient.publish(TOPIC_ACK, seenCmdAcks[cachedIdx].c_str());
    return;
  }

  String cmd = String(cmdRaw);
  bool ok = false;
  String detail = "unknown command";

  if (cmd == "mode") {
    const char* valRaw = cmdDoc["value"];
    String val = valRaw ? String(valRaw) : "";
    if (val == "normal" || val == "earthquake") {
      deviceMode = val;
      ok = true;
      detail = String("mode set to ") + val;
    } else {
      detail = "invalid mode";
    }
  } else if (cmd == "laser") {
    if (cmdDoc["value"].is<bool>()) {
      laserEnabled = cmdDoc["value"].as<bool>();
      digitalWrite(LASER_PIN, laserEnabled ? HIGH : LOW);
      ok = true;
      detail = laserEnabled ? "laser on" : "laser off";
    } else {
      detail = "missing boolean value";
    }
  } else if (cmd == "buzzer_test") {
    buzzerTestUntilMillis = millis() + 500UL;
    ok = true;
    detail = "buzzer test pulse";
  } else if (cmd == "rebaseline") {
    const char* tokRaw = cmdDoc["token"];
    if (tokRaw && String(tokRaw) == "CONFIRM") {
      ok = true;
      detail = "rebaseline acknowledged";
    } else {
      detail = "missing or invalid CONFIRM token";
    }
  }

  JsonDocument ackDoc;
  ackDoc["id"] = id;
  ackDoc["ok"] = ok;
  ackDoc["detail"] = detail;
  String ackOut;
  serializeJson(ackDoc, ackOut);
  recordCmdAck(id, ackOut);
  mqttClient.publish(TOPIC_ACK, ackOut.c_str());
}

void setupWifiAndMqtt() {
  if (strlen(WIFI_SSID) == 0) {
    Serial.println("[WiFi] No WIFI_SSID configured; running Serial JSON only.");
    return;
  }
  Serial.println("[WiFi] connecting...");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");

  if (strlen(MQTT_BROKER_IP) > 0) {
    mqttClient.setServer(MQTT_BROKER_IP, MQTT_BROKER_PORT);
    mqttClient.setBufferSize(1024);
    mqttClient.setKeepAlive(30);
    mqttClient.setCallback(handleMqttMessage);
  }
}

void maintainConnectivity() {
  if (strlen(WIFI_SSID) == 0 || WiFi.status() != WL_CONNECTED) return;
  if (strlen(MQTT_BROKER_IP) == 0) return;

  if (!mqttClient.connected()) {
    unsigned long now = millis();
    if (now - lastMqttAttemptMillis >= MQTT_RETRY_INTERVAL_MS) {
      lastMqttAttemptMillis = now;
      if (mqttClient.connect("buildpulse-pillar1-esp32", TOPIC_STATUS, 1, true, "offline")) {
        mqttClient.publish(TOPIC_STATUS, "online", true);
        mqttClient.subscribe(TOPIC_CMD, 1);
      }
    }
  } else {
    mqttClient.loop();
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);

  prefs.begin("buildpulse", false);
  bootCount = prefs.getUInt("boot_count", 0) + 1;
  prefs.putUInt("boot_count", bootCount);
  prefs.end();

  pinMode(LASER_PIN, OUTPUT);
  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(LASER_PIN, laserEnabled ? HIGH : LOW);
  digitalWrite(BUZZER_PIN, LOW);
  setRGB(false, false, false);

  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  analogSetPinAttenuation(RAIN_PIN, ADC_11db);
  analogSetPinAttenuation(SOIL_PIN, ADC_11db);
  analogSetPinAttenuation(WATER_PIN, ADC_11db);
  analogSetPinAttenuation(MQ2_PIN, ADC_11db);
  if (ENABLE_PIEZO) {
    analogSetPinAttenuation(PIEZO_PIN, ADC_11db);
  }

  dht.begin();
  mpuPresent = probeMpu();
  bootMillis = millis();

  setupWifiAndMqtt();
}

void loop() {
  maintainConnectivity();

  unsigned long now = millis();
  if (ENABLE_PIEZO && (now - lastPiezoSampleMillis >= 10)) {
    lastPiezoSampleMillis = now;
    int pz = analogRead(PIEZO_PIN);
    if (pz < 0) pz = 0;
    if (pz > 4095) pz = 4095;
    if (pz > piezoPeakWindow) piezoPeakWindow = pz;
    bool above = (pz >= PIEZO_BURST_THRESHOLD);
    if (above && !piezoAboveThresh) {
      piezoBurstsWindow++;
    }
    piezoAboveThresh = above;
  }

  bool buzzerPulseActive = (now < buzzerTestUntilMillis);

  unsigned long interval = (deviceMode == "earthquake") ? EARTHQUAKE_INTERVAL_MS : NORMAL_INTERVAL_MS;
  if (now - lastSampleMillis < interval) {
    if (!buzzerPulseActive && buzzerTestUntilMillis > 0 && now >= buzzerTestUntilMillis) {
      buzzerTestUntilMillis = 0;
    }
    return;
  }
  lastSampleMillis = now;

  const int rainRaw  = readMedian16(RAIN_PIN);
  const int soilRaw  = readMedian16(SOIL_PIN);
  const int waterRaw = readMedian16(WATER_PIN);
  const bool okRain  = true;
  const bool okSoil  = true;
  const bool okWater = true;

  bool okMq2 = ENABLE_MQ2;
  int mq2Raw = okMq2 ? readMedian16(MQ2_PIN) : 0;

  float tempC = dht.readTemperature();
  float humPct = dht.readHumidity();
  bool okDht = !isnan(tempC) && !isnan(humPct) &&
               tempC >= -40.0f && tempC <= 80.0f &&
               humPct >= 0.0f && humPct <= 100.0f;

  float tiltX = 0.0f, tiltY = 0.0f, vibG = 0.0f;
  bool okMpu = readMpuSample(tiltX, tiltY, vibG);

  bool okPiezo = ENABLE_PIEZO;
  int piezoPeak = okPiezo ? piezoPeakWindow : 0;
  int piezoBursts = okPiezo ? piezoBurstsWindow : 0;
  piezoPeakWindow = 0;
  piezoBurstsWindow = 0;

  // Fail-safe local alert checks (cannot be disabled by commands)
  bool mq2Ready = (now - bootMillis >= MQ2_STARTUP_WAIT_MS);
  bool gasAlarm = okMq2 && mq2Ready && (mq2Raw >= MQ2_RAW_ALARM_THRESHOLD);
  bool waterAlarm = okWater && (waterRaw >= WATER_PRESENT_THRESHOLD);
  bool tempAlarm = okDht && (tempC >= TEMPERATURE_ALARM_C);
  bool localAlert = gasAlarm || waterAlarm || tempAlarm;
  bool rainWet = okRain && (rainRaw <= RAIN_WET_THRESHOLD);

  if (localAlert) {
    setRGB(true, false, false);
  } else if (rainWet) {
    setRGB(false, false, true);
  } else {
    setRGB(false, true, false);
  }
  digitalWrite(BUZZER_PIN, (localAlert || buzzerPulseActive) ? HIGH : LOW);

  String effectiveMode = deviceMode;
  if (!okDht && effectiveMode == "normal") {
    effectiveMode = "fault";
  }

  JsonDocument doc;
  doc["schema_version"] = 1;
  doc["node_id"] = NODE_ID;
  doc["seq"] = seqCounter++;
  doc["ts"] = getEpochSeconds();
  doc["uptime_ms"] = (uint64_t)now;

  doc["rain_raw"]  = rainRaw;
  doc["soil_raw"]  = soilRaw;
  doc["water_raw"] = waterRaw;
  if (okMq2) {
    doc["mq2_raw"] = mq2Raw;
  } else {
    doc["mq2_raw"] = nullptr;
  }

  if (okDht) {
    doc["temp_c"] = roundf(tempC * 10.0f) / 10.0f;
    doc["humidity"] = roundf(humPct * 10.0f) / 10.0f;
  } else {
    doc["temp_c"] = nullptr;
    doc["humidity"] = nullptr;
  }

  if (okMpu) {
    doc["tilt_x_deg"] = roundf(tiltX * 100.0f) / 100.0f;
    doc["tilt_y_deg"] = roundf(tiltY * 100.0f) / 100.0f;
    doc["vib_g"] = roundf(vibG * 1000.0f) / 1000.0f;
  } else {
    doc["tilt_x_deg"] = nullptr;
    doc["tilt_y_deg"] = nullptr;
    doc["vib_g"] = nullptr;
  }

  if (okPiezo) {
    doc["piezo_peak"] = piezoPeak;
    doc["piezo_bursts"] = piezoBursts;
  } else {
    doc["piezo_peak"] = nullptr;
    doc["piezo_bursts"] = nullptr;
  }

  JsonObject okObj = doc["ok"].to<JsonObject>();
  okObj["rain"]  = okRain;
  okObj["soil"]  = okSoil;
  okObj["water"] = okWater;
  okObj["mq2"]   = okMq2;
  okObj["dht"]   = okDht;
  okObj["mpu"]   = okMpu;
  okObj["piezo"] = okPiezo;

  doc["mode"] = effectiveMode;
  doc["local_alert"] = localAlert;
  doc["fw"] = FW_VERSION;

  if (WiFi.status() == WL_CONNECTED) {
    int rssi = WiFi.RSSI();
    if (rssi >= -120 && rssi <= 0) {
      doc["rssi_dbm"] = rssi;
    }
  }
  doc["free_heap"] = (uint32_t)ESP.getFreeHeap();
  doc["boot_count"] = bootCount;

  String jsonLine;
  serializeJson(doc, jsonLine);
  Serial.println(jsonLine);

  if (mqttClient.connected()) {
    mqttClient.publish(TOPIC_TELEMETRY, jsonLine.c_str());
  }
}
