from datetime import datetime, timezone, timedelta
from typing import Optional, Literal, Dict, Any, List
from pydantic import BaseModel, Field, EmailStr, model_validator, field_validator, ConfigDict


class LoginIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=255, description="Email or username")
    password: str = Field(min_length=1, max_length=200)
    remember_me: bool = False


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)
    role: Literal["ADMIN", "ENGINEER", "OPERATOR", "VIEWER"] = "VIEWER"


class TransformerIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_\-]{2,32}$")
    name: str = ""
    location: str = ""
    capacity_kva: Optional[float] = Field(None, gt=0, le=100000)
    voltage_rating_v: float = Field(415.0, gt=0, le=40000)
    phase_config: Literal["THREE_PHASE", "SINGLE_PHASE"] = "THREE_PHASE"
    expected_interval_s: int = Field(60, ge=1, le=86400)
    thresholds: Dict[str, float] = {}


class TransformerUpdate(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    capacity_kva: Optional[float] = Field(None, gt=0, le=100000)
    voltage_rating_v: Optional[float] = Field(None, gt=0, le=40000)
    expected_interval_s: Optional[int] = Field(None, ge=1, le=86400)
    thresholds: Optional[Dict[str, float]] = None


class Current(BaseModel):
    R: float = Field(ge=0, le=5000); Y: float = Field(ge=0, le=5000); B: float = Field(ge=0, le=5000)


class LineVoltage(BaseModel):
    RY: float = Field(ge=0, le=50000); YB: float = Field(ge=0, le=50000); BR: float = Field(ge=0, le=50000)


class PhaseVoltage(BaseModel):
    RN: float = Field(ge=0, le=30000); YN: float = Field(ge=0, le=30000); BN: float = Field(ge=0, le=30000)


class ReadingIn(BaseModel):
    """Provisional ESP32 payload. Ranges below are generic sanity limits, not sensor specs: tune to hardware."""
    model_config = ConfigDict(extra="forbid")
    transformer_id: str = Field(min_length=2, max_length=32)
    timestamp: datetime
    temperature: Optional[float] = Field(None, ge=-40, le=250)
    current: Optional[Current] = None
    voltage: Optional[LineVoltage] = None            # line-to-line
    voltage_phase: Optional[PhaseVoltage] = None     # phase-to-neutral alternative
    oil_level: Optional[Literal["NORMAL", "LOW"]] = None
    oil_level_percent: Optional[float] = Field(None, ge=0, le=100)
    frequency: Optional[float] = Field(None, ge=40, le=70)
    sensor_status: Literal["ONLINE", "ERROR"] = "ONLINE"

    @field_validator("timestamp")
    @classmethod
    def ts_ok(cls, v):
        if v.tzinfo is None:
            raise ValueError("timestamp must include a UTC offset (e.g. 2026-12-21T12:00:00Z)")
        v = v.astimezone(timezone.utc)
        if v > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("timestamp is in the future")
        return v

    @model_validator(mode="after")
    def complete(self):
        if self.sensor_status == "ONLINE":
            if self.temperature is None or self.current is None or not (self.voltage or self.voltage_phase):
                raise ValueError("ONLINE readings require temperature, current and voltage (line or phase)")
        if self.oil_level is not None and self.oil_level_percent is not None:
            raise ValueError("send either oil_level or oil_level_percent, not both")
        return self


class PredictionRun(BaseModel):
    transformer_id: str
    data_source: Literal["HISTORICAL_DATASET"] = "HISTORICAL_DATASET"


class MaintenanceCreate(BaseModel):
    transformer_id: str
    priority: Literal["HIGH", "MEDIUM", "LOW"]
    reason: str = Field(min_length=3, max_length=2000)
    reason_source: Literal["RULE", "SENSOR_ANOMALY", "MODEL", "HISTORICAL_PATTERN", "MANUAL"] = "MANUAL"
    recommended_action: Optional[str] = None
    assigned_to: Optional[int] = None


class MaintenanceUpdate(BaseModel):
    status: Optional[Literal["PENDING", "IN_PROGRESS", "COMPLETED"]] = None
    assigned_to: Optional[int] = None
    priority: Optional[Literal["HIGH", "MEDIUM", "LOW"]] = None
    notes: Optional[str] = Field(None, max_length=4000)


class DatasetValidate(BaseModel):
    dataset_id: int
    import_records: bool = False
