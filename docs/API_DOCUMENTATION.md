# TrafoSense API (base: `/api/v1`, interactive docs at `/docs`)
Auth: `Authorization: Bearer <jwt>` (login). Devices: `X-Device-Key: <key>` (issued per transformer by an admin; hash stored only).
Errors: `{"success":false,"error":{"status","message","details?"}}`.

| Area | Endpoints | Roles |
|---|---|---|
| Auth | POST auth/login, auth/logout, auth/change-password, auth/forgot-password; GET auth/me | all |
| Users | GET/POST users; GET users/assignable | Admin (assignable: any) |
| Transformers | GET transformers (q, location, status, sort, order, page), GET transformers/{code}, POST, PUT, POST {code}/device-key | read: all; write: Admin |
| Dashboard | GET dashboard/summary | all |
| Sensors | POST sensors/readings (device), GET sensors/latest/{code}, history/{code}, status/{code} | read: all |
| Predictions | POST predictions/run, GET predictions/history/{code}, GET models/status, models/evaluation | run: Admin/Engineer/Operator |
| Maintenance | GET maintenance, maintenance/history, maintenance/suggestions; POST; PUT {id} | create/assign: Admin/Engineer; status: +Operator |
| Alerts | GET alerts; POST alerts/{id}/acknowledge, /resolve | ack/resolve: Admin/Engineer/Operator |
| Reports | GET reports/health, predictions, maintenance, alerts; GET reports/export/csv?type=; export/pdf?type= | all |
| Datasets | POST datasets/upload, datasets/validate; GET datasets/status | Admin/Engineer |

## Sensor payload (provisional; adjust to hardware)
```json
{"transformer_id":"TR-001","timestamp":"2026-12-21T12:00:00Z","temperature":65.5,
 "current":{"R":28.4,"Y":27.9,"B":29.1},"voltage":{"RY":433,"YB":432,"BR":434},
 "oil_level":"NORMAL","sensor_status":"ONLINE"}
```
Alternatives: `voltage_phase` {RN,YN,BN}; `oil_level_percent` instead of `oil_level`; optional `frequency`. Timestamp must carry a UTC offset and not be in the future. Unknown fields rejected. `sensor_status:"ERROR"` allows measurement-less messages. Duplicate (transformer, timestamp) returns 200 with `duplicate:true`.
Communication status: ONLINE ≤ ONLINE_SECONDS, STALE ≤ STALE_SECONDS, else OFFLINE; SENSOR_ERROR; DEMO for sample data (never live).
