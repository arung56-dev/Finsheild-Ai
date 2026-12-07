from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import FraudAlert, User
from app.utils.security import get_user_permissions, record_audit_log, require_permission

router = APIRouter(prefix="/api/alerts", tags=["Alert Queue"])

SLA_HOURS_BY_SEVERITY = {
    "Critical": 4,
    "High": 12,
    "Medium": 24,
    "Low": 48,
}
ALLOWED_ALERT_STATUSES = {"New", "Under Review", "Escalated", "Resolved", "False Positive"}
CLOSED_STATUSES = {"Resolved", "False Positive"}


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_sla(alert: FraudAlert, now: datetime) -> tuple[datetime, str]:
    hours = SLA_HOURS_BY_SEVERITY.get(alert.severity, 24)
    due = _utc(alert.sla_due_at) if alert.sla_due_at else (_utc(alert.detected_at) + timedelta(hours=hours))
    if alert.status in CLOSED_STATUSES:
        return due, "closed"
    remaining_s = (due - now).total_seconds()
    if remaining_s < 0:
        return due, "overdue"
    if remaining_s <= 2 * 3600:
        return due, "due_soon"
    return due, "ok"


class AlertAssignBody(BaseModel):
    assigned_to_id: Optional[int] = None


class BulkAlertStatusBody(BaseModel):
    alert_ids: list[str] = Field(min_length=1, max_length=200)
    status: str = Field(min_length=2, max_length=32)


@router.get("/assignees")
def list_alert_assignees(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    users = db.query(User).filter(User.is_active.is_(True)).order_by(User.id.asc()).all()
    return {
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "full_name": u.full_name,
                "role": u.role,
            }
            for u in users
        ]
    }


@router.get("")
def list_alerts(
    module: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    assigned_to_id: Optional[int] = Query(default=None),
    unassigned_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    now = datetime.now(timezone.utc)
    all_users = {u.id: u for u in db.query(User).all()}

    query = db.query(FraudAlert)
    if module:
        query = query.filter(FraudAlert.module == module)
    if severity:
        query = query.filter(FraudAlert.severity == severity)
    if status:
        query = query.filter(FraudAlert.status == status)
    if assigned_to_id is not None:
        query = query.filter(FraudAlert.assigned_to_id == assigned_to_id)
    elif unassigned_only:
        query = query.filter(FraudAlert.assigned_to_id.is_(None))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                FraudAlert.id.ilike(pat),
                FraudAlert.account_id.ilike(pat),
                FraudAlert.title.ilike(pat),
            )
        )

    total = query.count()
    items = (
        query.order_by(FraudAlert.risk_score.desc(), FraudAlert.detected_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Summary KPIs over all alerts
    open_alerts = db.query(FraudAlert).filter(~FraudAlert.status.in_(CLOSED_STATUSES)).all()
    overdue_count = sum(1 for a in open_alerts if _compute_sla(a, now)[1] == "overdue")
    critical_open = sum(1 for a in open_alerts if a.severity == "Critical")
    assigned_to_me = sum(1 for a in open_alerts if a.assigned_to_id == current_user.id)

    out_items = []
    for a in items:
        due, sla_status = _compute_sla(a, now)
        assignee = all_users.get(a.assigned_to_id) if a.assigned_to_id else None
        out_items.append(
            {
                "id": a.id,
                "module": a.module,
                "account_id": a.account_id,
                "transaction_id": a.transaction_id,
                "login_event_id": a.login_event_id,
                "cluster_id": a.cluster_id,
                "title": a.title,
                "severity": a.severity,
                "risk_score": a.risk_score,
                "confidence": a.confidence,
                "status": a.status,
                "assigned_to_id": a.assigned_to_id,
                "assignee_username": assignee.username if assignee else None,
                "assignee_full_name": assignee.full_name if assignee else None,
                "sla_due_at": due.isoformat(),
                "sla_status": sla_status,
                "detected_at": _utc(a.detected_at).isoformat(),
            }
        )

    return {
        "kpis": {
            "open_count": len(open_alerts),
            "overdue_count": overdue_count,
            "critical_open": critical_open,
            "assigned_to_me": assigned_to_me,
        },
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
        "items": out_items,
    }


@router.patch("/{alert_id}/assign")
def assign_alert(
    alert_id: str,
    payload: AlertAssignBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("investigate")),
):
    alert = db.query(FraudAlert).filter(FraudAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")

    assignee_name = "Unassigned"
    if payload.assigned_to_id is not None:
        assignee = db.query(User).filter(User.id == payload.assigned_to_id).first()
        if not assignee:
            raise HTTPException(status_code=404, detail=f"User {payload.assigned_to_id} not found.")
        assignee_name = assignee.username

    alert.assigned_to_id = payload.assigned_to_id
    if alert.status == "New" and payload.assigned_to_id is not None:
        alert.status = "Under Review"
    if alert.sla_due_at is None:
        hours = SLA_HOURS_BY_SEVERITY.get(alert.severity, 24)
        alert.sla_due_at = _utc(alert.detected_at) + timedelta(hours=hours)

    record_audit_log(
        db,
        user=current_user,
        action="ALERT_ASSIGN",
        resource_type="fraud_alert",
        resource_id=alert.id,
        details=f"assigned_to_id={payload.assigned_to_id}, assignee={assignee_name}",
    )
    db.commit()
    return {
        "id": alert.id,
        "status": alert.status,
        "assigned_to_id": alert.assigned_to_id,
        "assignee_username": assignee_name if payload.assigned_to_id is not None else None,
    }


@router.post("/bulk-status")
def bulk_update_alert_status(
    payload: BulkAlertStatusBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("investigate")),
):
    if payload.status not in ALLOWED_ALERT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Unsupported status '{payload.status}'.")

    perms = get_user_permissions(db, current_user)
    if payload.status == "Escalated" and "escalate" not in perms:
        raise HTTPException(status_code=403, detail="Role lacks 'escalate' permission.")
    if payload.status in CLOSED_STATUSES and "resolve" not in perms:
        raise HTTPException(status_code=403, detail="Role lacks 'resolve' permission.")

    alerts = db.query(FraudAlert).filter(FraudAlert.id.in_(payload.alert_ids)).all()
    if not alerts:
        raise HTTPException(status_code=404, detail="No matching alerts found.")

    updated_ids = []
    for a in alerts:
        a.status = payload.status
        updated_ids.append(a.id)

    record_audit_log(
        db,
        user=current_user,
        action="ALERT_BULK_STATUS",
        resource_type="fraud_alert",
        resource_id=",".join(updated_ids[:10]),
        details=f"status={payload.status}, count={len(updated_ids)}",
    )
    db.commit()
    return {"updated_count": len(updated_ids), "status": payload.status, "updated_ids": updated_ids}
