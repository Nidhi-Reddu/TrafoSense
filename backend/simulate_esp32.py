"""Send realistic test readings to the API, mimicking the ESP32 (these ARE test data, not real sensor data).
  python simulate_esp32.py --code TR-001 --key tsk_xxx [--url http://localhost:8000] [--count 10] [--overload]"""
import argparse, random, time
from datetime import datetime, timezone
import httpx
a = argparse.ArgumentParser()
a.add_argument("--code", required=True); a.add_argument("--key", required=True); a.add_argument("--url", default="http://localhost:8000")
a.add_argument("--count", type=int, default=10); a.add_argument("--interval", type=float, default=2); a.add_argument("--overload", action="store_true")
x = a.parse_args()
for i in range(x.count):
    base = 140 if x.overload else 70
    p = {"transformer_id": x.code, "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "temperature": round(random.uniform(60, 70) + (30 if x.overload else 0), 1),
         "current": {k: round(base * random.uniform(.95, 1.05), 1) for k in "RYB"},
         "voltage": {k: round(random.uniform(410, 420), 1) for k in ("RY", "YB", "BR")}, "oil_level": "NORMAL", "sensor_status": "ONLINE"}
    r = httpx.post(f"{x.url}/api/v1/sensors/readings", json=p, headers={"X-Device-Key": x.key}); print(r.status_code, r.json()); time.sleep(x.interval)
