from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.core.deps import current_user, ADMIN, bearer, client_ip
from app.core.security import verify_password, hash_password, create_token, decode_token, rate_limit
from app.database.session import get_db
from app.models import User, RevokedToken
from app.schemas import LoginIn, PasswordChange, UserCreate
from app.services.common import audit

router = APIRouter(tags=["auth"])
DUMMY = hash_password("dummy-password-for-timing")


def user_out(u):
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "notification_prefs": u.notification_prefs or {}}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    rate_limit(f"login:{ip}", 10, 60)
    u = db.query(User).filter(or_(User.email == body.identifier.lower(), User.username == body.identifier)).first()
    ok = verify_password(body.password, u.password_hash if u else DUMMY)
    if not (u and ok and u.is_active):
        audit(db, None, "LOGIN_FAILED", "user", {"identifier": body.identifier[:80]}, ip)
        raise HTTPException(401, "Invalid credentials")
    tok, exp = create_token(u.id, u.role, body.remember_me)
    audit(db, u, "LOGIN", "user", {}, ip)
    return {"access_token": tok, "token_type": "bearer", "expires_at": exp, "user": user_out(u)}


@router.post("/auth/logout")
def logout(request: Request, cred=Depends(bearer), u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = decode_token(cred.credentials)
    db.merge(RevokedToken(jti=p["jti"], expires_at=datetime.fromtimestamp(p["exp"], timezone.utc)))
    db.commit(); audit(db, u, "LOGOUT", "user", {}, client_ip(request))
    return {"success": True}


@router.get("/auth/me")
def me(u: User = Depends(current_user)):
    return user_out(u)


@router.post("/auth/change-password")
def change_password(body: PasswordChange, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, u.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    u.password_hash = hash_password(body.new_password); db.commit()
    audit(db, u, "PASSWORD_CHANGED", "user")
    return {"success": True}


@router.post("/auth/forgot-password")
def forgot(body: dict, request: Request, db: Session = Depends(get_db)):
    """No email service is configured: request is audit-logged and an administrator resets the password."""
    rate_limit(f"forgot:{client_ip(request)}", 5, 300)
    audit(db, None, "PASSWORD_RESET_REQUESTED", "user", {"identifier": str(body.get("identifier", ""))[:80]}, client_ip(request))
    return {"success": True, "message": "If the account exists, an administrator has been notified to reset the password."}


@router.get("/users")
def users(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    return [user_out(u) | {"is_active": u.is_active} for u in db.query(User).order_by(User.id)]


@router.get("/users/assignable")
def assignable(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": u.id, "full_name": u.full_name, "role": u.role} for u in db.query(User).filter(User.is_active, User.role.in_(("ENGINEER", "OPERATOR", "ADMIN")))]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, request: Request, admin: User = Depends(ADMIN), db: Session = Depends(get_db)):
    if db.query(User).filter_by(email=body.email.lower()).first():
        raise HTTPException(409, "Email already exists")
    u = User(email=body.email.lower(), full_name=body.full_name, role=body.role, password_hash=hash_password(body.password))
    db.add(u); db.commit(); audit(db, admin, "USER_CREATED", "user", {"email": u.email, "role": u.role}, client_ip(request))
    return user_out(u)


@router.put("/users/me/preferences")
def prefs(body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    u.notification_prefs = {k: bool(v) for k, v in body.items() if isinstance(k, str)}; db.commit()
    return user_out(u)
