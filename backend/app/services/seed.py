import math, random, secrets, logging
from datetime import timedelta
from app.core.config import settings
from app.core.security import hash_password
from app.models import User, Transformer, SensorReading, Alert, MaintenanceRecord, utcnow
from app.services.common import rated_current

log = logging.getLogger("trafosense")


def seed(db):
    if not db.query(User).filter_by(role="ADMIN").first():
        pw = settings.SEED_ADMIN_PASSWORD or secrets.token_urlsafe(12)
        db.add(User(email=settings.SEED_ADMIN_EMAIL.lower(), username="admin", full_name="System Administrator", role="ADMIN", password_hash=hash_password(pw)))
        db.commit()
        if not settings.SEED_ADMIN_PASSWORD:
            print(f"\n=== TrafoSense seeded admin: {settings.SEED_ADMIN_EMAIL} / {pw}  (shown once; set SEED_ADMIN_PASSWORD in .env to choose) ===\n")
    if settings.DEMO_MODE and not db.query(Transformer).filter_by(is_demo=True).first():
        seed_demo(db)


def seed_demo(db):
    """All rows are flagged is_demo and labelled DEMO / SAMPLE. They never count as live ESP32 data."""
    rnd = random.Random(7)
    locs = ["Cuttack Zone-1", "Bhubaneswar North", "Puri Substation", "Rourkela Feeder-4", "Sambalpur West"]
    caps = [100, 200, 160, 250, 100]
    now = utcnow().replace(second=0, microsecond=0)
    for i in range(5):
        t = Transformer(code=f"DEMO-{i+1:03d}", name=f"Demo Transformer {i+1}", location=locs[i], capacity_kva=caps[i], voltage_rating_v=415.0,
                        rated_current_a=rated_current(caps[i], 415.0), is_demo=True)
        db.add(t); db.flush()
        stress = [0.55, 0.8, 1.0, 1.15, 0.6][i]
        for k in range(96):  # 48 h at 30 min
            ts = now - timedelta(minutes=30 * (95 - k))
            day = 0.5 + 0.5 * math.sin((ts.hour - 8) / 24 * 2 * math.pi)
            load = t.rated_current_a * stress * (0.6 + 0.4 * day)
            I = [load * (1 + rnd.uniform(-.04, .04) + (0.12 if (i == 3 and c == 0) else 0)) for c in range(3)]
            temp = 38 + 40 * (max(I) / t.rated_current_a) * 0.7 + rnd.uniform(-1.5, 1.5)
            V = [415 + rnd.uniform(-6, 6) for _ in range(3)]
            db.add(SensorReading(transformer_id=t.id, device_timestamp=ts, received_at=ts, delay_seconds=0, temperature=round(temp, 1),
                                 i_r=round(I[0], 1), i_y=round(I[1], 1), i_b=round(I[2], 1), v_ry=round(V[0], 1), v_yb=round(V[1], 1), v_br=round(V[2], 1),
                                 oil_level="LOW" if i == 3 else "NORMAL", loading_pct=round(max(I) / t.rated_current_a * 100, 1),
                                 sensor_status="ONLINE", is_demo=True, source="DEMO_SAMPLE"))
        if i == 3:
            db.add(Alert(transformer_id=t.id, alert_type="OVERLOADING", severity="CRITICAL", description="[DEMO / SAMPLE] Sample overload alert",
                         data_source="DEMO_SAMPLE", is_demo=True))
            db.add(Alert(transformer_id=t.id, alert_type="LOW_OIL_LEVEL", severity="WARNING", description="[DEMO / SAMPLE] Sample low-oil alert",
                         data_source="DEMO_SAMPLE", is_demo=True))
            db.add(MaintenanceRecord(transformer_id=t.id, priority="HIGH", reason="[DEMO / SAMPLE] Sample: inspect oil level and loading", reason_source="DEMO_SAMPLE",
                                     recommended_action="Inspect oil-level abnormalities; check phase-wise loading imbalance.", is_demo=True))
    db.commit()
