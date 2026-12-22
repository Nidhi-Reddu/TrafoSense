# TrafoSense: Predict Early. Protect Smarter.
Transformer health monitoring and predictive maintenance. **Status: backend, ML pipeline, firmware skeleton complete and tested; React frontend is the next stage.**

## Backend setup (Windows PowerShell)
```powershell
cd trafosense
copy .env.example .env          # then edit SECRET_KEY and SEED_ADMIN_PASSWORD
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000/docs. First start seeds the admin (`admin@trafosense.local` / `SEED_ADMIN_PASSWORD`, or a random password printed once) and, with `DEMO_MODE=true`, five transformers labelled DEMO / SAMPLE.
Production DB: set `DATABASE_URL` to PostgreSQL and run `alembic upgrade head`.

## Test
`python -m pytest tests -q`

## Connect an ESP32 (or the simulator)
1. Create the real transformer (admin): `POST /api/v1/transformers {"code":"TR-001","location":"...","capacity_kva":100}`
2. `POST /api/v1/transformers/TR-001/device-key` → copy the key (shown once).
3. `python simulate_esp32.py --code TR-001 --key tsk_... --count 10`  (test data only)
4. Real device: `firmware/trafosense_esp32.ino` (sensor functions are placeholders to calibrate). Use HTTPS in production.

## ML (private dataset stays local)
Put the CSV in `private_data/` (git-ignored), fill `backend/app/ml/schema.json` from the data dictionary, then `python -m app.ml.train --csv ../private_data/file.csv` and, after reviewing metrics, `--promote <version>`. See docs/ML_DOCUMENTATION.md.

## Rules enforced in code
Demo rows are flagged and never counted as live; stale/offline data is never shown as live; no model → `DEMO` prediction with null risk/probability/horizon; no fabricated metrics.
Known limits: in-memory rate limiter (single process); forgot-password only audit-logs (no email service); thresholds are placeholders.
