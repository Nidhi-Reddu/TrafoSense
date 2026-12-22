from datetime import datetime, timezone
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
import jwt
from app.database.session import get_db
from app.core.security import decode_token
from app.models import User, RevokedToken

bearer = HTTPBearer(auto_error=False)


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred:
        raise HTTPException(401, "Not authenticated")
    try:
        p = decode_token(cred.credentials)
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    if db.get(RevokedToken, p["jti"]):
        raise HTTPException(401, "Token revoked")
    u = db.get(User, int(p["sub"]))
    if not u or not u.is_active:
        raise HTTPException(401, "User inactive or missing")
    return u


def require(*roles):
    def dep(u: User = Depends(current_user)) -> User:
        if u.role not in roles:
            raise HTTPException(403, f"Role {u.role} is not permitted for this action")
        return u
    return dep


ADMIN = require("ADMIN")
STAFF = require("ADMIN", "ENGINEER")
OPS = require("ADMIN", "ENGINEER", "OPERATOR")
ANY = current_user


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""
