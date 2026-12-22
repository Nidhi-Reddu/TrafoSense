from datetime import datetime, timezone
from sqlalchemy import (Column, Integer, String, Float, DateTime, Boolean, ForeignKey, JSON, Text,
                        UniqueConstraint, Index, CheckConstraint)
from sqlalchemy.orm import relationship
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


def aware(dt):
    """SQLite drops tzinfo; all stored datetimes are UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


ROLES = ("ADMIN", "ENGINEER", "OPERATOR", "VIEWER")


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(64), unique=True, nullable=True)
    full_name = Column(String(120), nullable=False, default="")
    password_hash = Column(String(255), nullable=False)
    role = Column(String(16), nullable=False, default="VIEWER")
    is_active = Column(Boolean, default=True, nullable=False)
    notification_prefs = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("role in ('ADMIN','ENGINEER','OPERATOR','VIEWER')", name="ck_user_role"),)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    jti = Column(String(64), primary_key=True)
    expires_at = Column(DateTime(timezone=True))


class Transformer(Base):
    __tablename__ = "transformers"
    id = Column(Integer, primary_key=True)
    code = Column(String(32), unique=True, nullable=False, index=True)  # e.g. TR-001
    name = Column(String(120), default="")
    location = Column(String(200), default="", index=True)
    capacity_kva = Column(Float, nullable=True)
    voltage_rating_v = Column(Float, default=415.0)
    phase_config = Column(String(32), default="THREE_PHASE")
    rated_current_a = Column(Float, nullable=True)  # derived: kVA*1000/(sqrt3*V)
    expected_interval_s = Column(Integer, default=60)
    thresholds = Column(JSON, default=dict)  # overrides of DEFAULT_THRESHOLDS
    is_demo = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("capacity_kva is null or capacity_kva > 0", name="ck_tr_cap"),)


class DeviceCredential(Base):
    __tablename__ = "device_credentials"
    id = Column(Integer, primary_key=True)
    transformer_id = Column(Integer, ForeignKey("transformers.id"), nullable=False, index=True)
    key_hash = Column(String(64), unique=True, nullable=False)
    label = Column(String(80), default="")
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class SensorReading(Base):
    """Source A: ESP32_LIVE (or DEMO_SAMPLE when is_demo). Never holds Hackathon dataset rows."""
    __tablename__ = "sensor_readings"
    id = Column(Integer, primary_key=True)
    transformer_id = Column(Integer, ForeignKey("transformers.id"), nullable=False)
    device_timestamp = Column(DateTime(timezone=True), nullable=False)
    received_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    delay_seconds = Column(Float)
    temperature = Column(Float)
    i_r = Column(Float); i_y = Column(Float); i_b = Column(Float)
    v_ry = Column(Float); v_yb = Column(Float); v_br = Column(Float)
    v_rn = Column(Float); v_yn = Column(Float); v_bn = Column(Float)
    oil_level = Column(String(16))          # NORMAL | LOW (categorical, never converted to %)
    oil_level_percent = Column(Float)       # only if sensor reports numeric
    frequency = Column(Float)
    loading_pct = Column(Float)
    sensor_status = Column(String(16), default="ONLINE")
    is_demo = Column(Boolean, default=False, nullable=False)
    source = Column(String(16), default="ESP32_LIVE", nullable=False)
    __table_args__ = (UniqueConstraint("transformer_id", "device_timestamp", name="uq_reading_tr_ts"),
                      Index("ix_reading_tr_ts", "transformer_id", "device_timestamp"))


class DatasetFile(Base):
    __tablename__ = "dataset_files"
    id = Column(Integer, primary_key=True)
    original_name = Column(String(255))
    stored_name = Column(String(80), unique=True)
    sha256 = Column(String(64))
    size_bytes = Column(Integer)
    status = Column(String(16), default="UPLOADED")  # UPLOADED | VALID | INVALID | IMPORTED
    validation = Column(JSON)
    uploaded_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow)


class HistoricalRecord(Base):
    """Source B: HACKATHON_DATASET. Original columns kept in `data` JSON (schema in ml/schema.json)."""
    __tablename__ = "historical_transformer_records"
    id = Column(Integer, primary_key=True)
    dataset_id = Column(Integer, ForeignKey("dataset_files.id"), index=True)
    transformer_code = Column(String(64), index=True)
    record_timestamp = Column(DateTime(timezone=True), index=True)
    data = Column(JSON, nullable=False)
    source = Column(String(24), default="HACKATHON_DATASET", nullable=False)


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    id = Column(Integer, primary_key=True)
    version = Column(String(40), unique=True, nullable=False)
    name = Column(String(80))
    status = Column(String(16), default="NOT_TRAINED")  # NOT_TRAINED|TRAINING|TRAINED|VALIDATED|FAILED
    is_active = Column(Boolean, default=False)
    artifact_path = Column(String(300))
    feature_config = Column(JSON)
    training_meta = Column(JSON)
    calibrated = Column(Boolean, default=False)
    prediction_horizon = Column(String(40))  # only if trained/validated for it
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"
    id = Column(Integer, primary_key=True)
    model_id = Column(Integer, ForeignKey("model_registry.id"), index=True)
    split = Column(String(16))  # validation | test
    metrics = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Prediction(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True)
    transformer_id = Column(Integer, ForeignKey("transformers.id"), index=True)
    model_id = Column(Integer, ForeignKey("model_registry.id"), nullable=True)
    status = Column(String(24))  # PREDICTED | DEMO | FAILED
    risk_class = Column(String(16))
    predicted_label = Column(String(64))
    failure_probability = Column(Float)
    health_score = Column(Float)
    prediction_horizon = Column(String(40))
    contributing = Column(JSON)
    recommendations = Column(JSON)
    data_source = Column(String(24))
    message = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    id = Column(Integer, primary_key=True)
    transformer_id = Column(Integer, ForeignKey("transformers.id"), index=True)
    priority = Column(String(8), nullable=False)
    status = Column(String(16), default="PENDING", nullable=False)
    reason = Column(Text, nullable=False)
    reason_source = Column(String(32), default="MANUAL")  # RULE|SENSOR_ANOMALY|MODEL|MANUAL|DEMO_SAMPLE
    recommended_action = Column(Text)
    assigned_to = Column(Integer, ForeignKey("users.id"), nullable=True)
    notes = Column(Text)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime(timezone=True))
    transformer = relationship("Transformer")
    assignee = relationship("User")
    __table_args__ = (CheckConstraint("priority in ('HIGH','MEDIUM','LOW')", name="ck_m_pr"),
                      CheckConstraint("status in ('PENDING','IN_PROGRESS','COMPLETED')", name="ck_m_st"))


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True)
    transformer_id = Column(Integer, ForeignKey("transformers.id"), index=True)
    alert_type = Column(String(32), nullable=False)
    severity = Column(String(10), nullable=False)  # WARNING | CRITICAL
    description = Column(Text)
    data_source = Column(String(24), default="ESP32_LIVE")
    status = Column(String(14), default="OPEN", index=True)  # OPEN|ACKNOWLEDGED|RESOLVED
    value = Column(Float)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    last_seen_at = Column(DateTime(timezone=True), default=utcnow)
    acknowledged_by = Column(Integer, ForeignKey("users.id"))
    acknowledged_at = Column(DateTime(timezone=True))
    resolved_by = Column(Integer, ForeignKey("users.id"))
    resolved_at = Column(DateTime(timezone=True))
    transformer = relationship("Transformer")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(64), index=True)
    entity = Column(String(64))
    detail = Column(JSON)
    ip = Column(String(64))
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
