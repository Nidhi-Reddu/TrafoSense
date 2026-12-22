// TrafoSense ESP32 node – SKELETON. Sensor read functions are PLACEHOLDERS: calibrate to your hardware
// (PT100 + MAX31865, 3x CT clamps, ZMPT101B, oil level sensor). Do not treat the placeholder values as measurements.
// Create firmware/secrets.h (git-ignored) with: WIFI_SSID, WIFI_PASS, API_URL, DEVICE_KEY, TRANSFORMER_ID
// For SIM7600 4G, replace WiFiClientSecure/HTTPClient with TinyGSM + SSLClient; the JSON payload is identical.
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>
#include <time.h>
#include "secrets.h"

const uint32_t INTERVAL_MS = 60000;

bool readTemperature(float &t)          { return false; /* TODO: PT100 via MAX31865 */ }
bool readCurrents(float &r, float &y, float &b) { return false; /* TODO: 3x CT RMS */ }
bool readVoltages(float &ry, float &yb, float &br) { return false; /* TODO: ZMPT101B calibrated RMS */ }
const char* readOil()                   { return nullptr; /* "NORMAL" | "LOW" from the float switch; nullptr if unknown */ }

void isoNow(char *buf, size_t n) { time_t t = time(nullptr); struct tm g; gmtime_r(&t, &g); strftime(buf, n, "%Y-%m-%dT%H:%M:%SZ", &g); }

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  configTime(0, 0, "pool.ntp.org");              // valid UTC time is REQUIRED; server rejects naive/future timestamps
  while (time(nullptr) < 1700000000) delay(500);
}

void loop() {
  float t, r, y, b, ry, yb, br;
  StaticJsonDocument<512> d;
  char ts[25]; isoNow(ts, sizeof ts);
  d["transformer_id"] = TRANSFORMER_ID; d["timestamp"] = ts;
  bool ok = readTemperature(t) && readCurrents(r, y, b) && readVoltages(ry, yb, br);
  if (ok) {
    d["temperature"] = t;
    d["current"]["R"] = r; d["current"]["Y"] = y; d["current"]["B"] = b;
    d["voltage"]["RY"] = ry; d["voltage"]["YB"] = yb; d["voltage"]["BR"] = br;
    if (const char *o = readOil()) d["oil_level"] = o;
    d["sensor_status"] = "ONLINE";
  } else {
    d["sensor_status"] = "ERROR";                 // never send invented numbers when a sensor fails
  }
  String body; serializeJson(d, body);
  WiFiClientSecure c; c.setCACert(nullptr);       // TODO: pin your server CA certificate
  HTTPClient h; h.begin(c, API_URL "/api/v1/sensors/readings");
  h.addHeader("Content-Type", "application/json"); h.addHeader("X-Device-Key", DEVICE_KEY);
  int code = h.POST(body); Serial.printf("POST %d\n", code); h.end();
  delay(INTERVAL_MS);
}
