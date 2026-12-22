import hashlib, uuid, time, threading
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import bcrypt, jwt
from fastapi import HTTPException
from app.core.config import settings


def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode()[:72], h.encode())
    except ValueError:
        return False


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def create_token(user_id: int, role: str, remember: bool = False):
    exp = datetime.now(timezone.utc) + (timedelta(days=settings.REMEMBER_ME_DAYS) if remember
                                        else timedelta(minutes=settings.JWT_EXPIRE_MINUTES))
    jti = uuid.uuid4().hex
    tok = jwt.encode({"sub": str(user_id), "role": role, "jti": jti, "exp": exp}, settings.SECRET_KEY, algorithm="HS256")
    return tok, exp


def decode_token(tok: str) -> dict:
    return jwt.decode(tok, settings.SECRET_KEY, algorithms=["HS256"])


_hits = defaultdict(deque)
_lock = threading.Lock()


def rate_limit(key: str, limit: int, window: int = 60):
    """Simple in-memory sliding-window limiter (single process). Use Redis/gateway in production."""
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many requests")
        q.append(now)
