import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Account, Device, LoginEvent, User
from app.schemas.common import LoginEventCreate
from app.services.account_takeover_detection import (
    analyze_single_login_event,
    get_account_security_timeline,
    run_ato_detection_all,
)
from app.services.fraud_correlation import run_cross_module_correlation
from app.utils.security import record_audit_log, require_permission

router = APIRouter(prefix="/api/ato", tags=["Account Takeover Detection"])


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/logins")
def list_login_events(
    search: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    suspicious_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    agg = db.query(
        func.count(LoginEvent.id),
        func.coalesce(func.sum(case((LoginEvent.is_suspicious.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((LoginEvent.login_status == "failed", 1), else_=0)), 0),
    ).one()
    total_logins = int(agg[0] or 0)
    suspicious_count = int(agg[1] or 0)
    failed_count = int(agg[2] or 0)

    trusted_fps = {
        (acc_id, fp)
        for acc_id, fp in db.query(Device.account_id, Device.device_fingerprint)
        .filter(Device.is_trusted.is_(True))
        .all()
    }
    reg_devices_count = db.query(func.count(Device.id)).scalar() or 0

    query = db.query(LoginEvent)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                LoginEvent.id.ilike(pat),
                LoginEvent.account_id.ilike(pat),
                LoginEvent.device_name.ilike(pat),
                LoginEvent.approx_location.ilike(pat),
                LoginEvent.ip_address.ilike(pat),
            )
        )
    if risk_level:
        query = query.filter(LoginEvent.risk_level == risk_level)
    if suspicious_only:
        query = query.filter(LoginEvent.is_suspicious.is_(True))

    total = query.count()
    offset = (page - 1) * page_size
    page_items = query.order_by(LoginEvent.timestamp.desc()).offset(offset).limit(page_size).all()

    unrecognized_count = sum(
        1
        for acc_id, fp in db.query(LoginEvent.account_id, LoginEvent.device_fingerprint).all()
        if (acc_id, fp) not in trusted_fps
    )

    return {
        "stats": {
            "total_logins": total_logins,
            "suspicious_logins": suspicious_count,
            "failed_attempts": failed_count,
            "unrecognized_device_events": unrecognized_count,
            "registered_devices": int(reg_devices_count),
        },
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
        "items": [
            {
                "id": l.id,
                "account_id": l.account_id,
                "timestamp": _utc(l.timestamp).isoformat(),
                "device_fingerprint": l.device_fingerprint,
                "device_name": l.device_name,
                "browser": l.browser,
                "ip_address": l.ip_address,
                "approx_location": l.approx_location,
                "login_status": l.login_status,
                "auth_method": l.auth_method,
                "risk_score": l.risk_score,
                "risk_level": l.risk_level,
                "confidence": l.confidence,
                "is_suspicious": l.is_suspicious,
                "is_known_device": (l.account_id, l.device_fingerprint) in trusted_fps,
                "explanation": json.loads(l.explanation_json) if l.explanation_json else {},
            }
            for l in page_items
        ],
    }


@router.get("/accounts/{account_id}/intelligence")
def account_takeover_intelligence(
    account_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

    timeline_data = get_account_security_timeline(db, account_id)
    logins = (
        db.query(LoginEvent)
        .filter(LoginEvent.account_id == account_id)
        .order_by(LoginEvent.timestamp.desc())
        .all()
    )
    peak_login = max(logins, key=lambda l: l.risk_score) if logins else None
    trusted_fps = {d["device_fingerprint"] for d in timeline_data["devices"] if d["is_trusted"]}
    new_devices = [
        {
            "device_fingerprint": l.device_fingerprint,
            "device_name": l.device_name,
            "browser": l.browser,
            "first_seen_ip": l.ip_address,
            "approx_location": l.approx_location,
            "risk_score": l.risk_score,
        }
        for l in logins
        if l.device_fingerprint not in trusted_fps
    ]

    return {
        **timeline_data,
        "peak_ato_risk_score": peak_login.risk_score if peak_login else 0.0,
        "peak_ato_risk_level": peak_login.risk_level if peak_login else "Low",
        "peak_explanation": (
            json.loads(peak_login.explanation_json) if peak_login and peak_login.explanation_json else {}
        ),
        "newly_detected_devices": new_devices,
        "login_history": [
            {
                "id": l.id,
                "timestamp": _utc(l.timestamp).isoformat(),
                "device_name": l.device_name,
                "browser": l.browser,
                "ip_address": l.ip_address,
                "approx_location": l.approx_location,
                "login_status": l.login_status,
                "auth_method": l.auth_method,
                "risk_score": l.risk_score,
                "risk_level": l.risk_level,
                "is_suspicious": l.is_suspicious,
            }
            for l in logins
        ],
    }


@router.post("/logins", status_code=status.HTTP_201_CREATED)
def ingest_login_event(
    payload: LoginEventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    acc = db.query(Account).filter(Account.id == payload.account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail=f"Account {payload.account_id} not found")

    from ulid import ULID

    ev_id = f"LOG-{ULID()}"
    ts = _utc(payload.timestamp) if payload.timestamp else datetime.now(timezone.utc)
    ev = LoginEvent(
        id=ev_id,
        account_id=payload.account_id,
        timestamp=ts,
        device_fingerprint=payload.device_fingerprint,
        device_name=payload.device_name,
        browser=payload.browser,
        ip_address=payload.ip_address,
        approx_location=payload.approx_location,
        latitude=payload.latitude,
        longitude=payload.longitude,
        login_status=payload.login_status,
        auth_method=payload.auth_method,
        is_simulated=True,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)

    res = analyze_single_login_event(db, ev)
    if res["is_suspicious"]:
        run_cross_module_correlation(db, preserve_existing_notes=True)

    record_audit_log(
        db,
        user=current_user,
        action="INGEST_LOGIN_EVENT",
        resource_type="login_event",
        resource_id=ev.id,
        details=f"Account {ev.account_id} status={ev.login_status} risk={res['risk_score']}",
    )
    db.commit()
    return res


@router.post("/analyze")
def trigger_ato_analysis(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    res = run_ato_detection_all(db)
    record_audit_log(
        db,
        user=current_user,
        action="RUN_ATO_DETECTION",
        resource_type="module",
        resource_id="account_takeover",
        details=str(res),
    )
    db.commit()
    return res
