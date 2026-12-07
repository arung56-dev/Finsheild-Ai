from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import Role, TokenBlacklist, User
from app.schemas.common import LoginRequest, TokenResponse, UserCreate, UserOut
from app.utils.rate_limit import login_rate_limiter
from app.utils.security import (
    create_access_token,
    get_current_token_payload,
    get_current_user,
    hash_password,
    record_audit_log,
    require_permission,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["Authentication & Users"])


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    uname = payload.username.strip()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{uname.lower()}:{client_ip}"

    if login_rate_limiter.is_blocked(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again in 15 minutes.",
        )

    user = db.query(User).filter(User.username == uname).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        login_rate_limiter.record_failure(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    login_rate_limiter.reset(rate_key)
    token = create_access_token(user_id=user.id, username=user.username, role=user.role)
    record_audit_log(
        db,
        user=user,
        action="LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        details="User signed in",
    )
    db.commit()
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/auth/demo-login", response_model=TokenResponse)
def demo_login(role: str, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.demo_features_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login requires ENVIRONMENT=development and ENABLE_DEMO_LOGIN=true",
        )
    if role not in ("admin", "analyst", "investigator"):
        raise HTTPException(status_code=400, detail="Invalid demo role")
    user = db.query(User).filter(User.username == role, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"Demo user '{role}' not seeded")
    token = create_access_token(user_id=user.id, username=user.username, role=user.role)
    record_audit_log(
        db,
        user=user,
        action="DEMO_LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        details="Dev demo sign in",
    )
    db.commit()
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.post("/auth/logout")
def logout(
    payload: dict = Depends(get_current_token_payload),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jti = payload.get("jti")
    exp_ts = payload.get("exp")
    if jti:
        exists = db.query(TokenBlacklist).filter(TokenBlacklist.jti == jti).first()
        if not exists:
            expires_at = (
                datetime.fromtimestamp(exp_ts, tz=timezone.utc)
                if isinstance(exp_ts, (int, float))
                else datetime.now(timezone.utc)
            )
            db.add(TokenBlacklist(jti=jti, user_id=current_user.id, expires_at=expires_at))

    record_audit_log(
        db,
        user=current_user,
        action="LOGOUT",
        resource_type="user",
        resource_id=str(current_user.id),
        details="User signed out and token revoked",
    )
    db.commit()
    return {"status": "logged_out"}


@router.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("user_management")),
):
    users = db.query(User).order_by(User.id.asc()).all()
    return [UserOut.model_validate(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user_endpoint(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("user_management")),
):
    role_obj = db.query(Role).filter(Role.name == payload.role).first()
    if not role_obj:
        raise HTTPException(status_code=400, detail=f"Unknown role '{payload.role}'")
    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=409, detail="Username or email already exists")

    user = User(
        username=payload.username.strip(),
        email=payload.email.strip(),
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        role_id=role_obj.id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit_log(
        db,
        user=current_user,
        action="CREATE_USER",
        resource_type="user",
        resource_id=str(user.id),
        details=f"Created user '{user.username}' with role '{user.role}'",
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)
