from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import AuditLog, User
from app.schemas.common import DemoResetRequest, DemoScenarioRequest
from app.services.synthetic_data import inject_demo_scenario, run_full_pipeline, seed_baseline_dataset
from app.utils.security import record_audit_log, require_permission

router = APIRouter(prefix="/api", tags=["Demo & System Controls"])


def _ensure_demo_allowed():
    if get_settings().is_production:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo endpoints are disabled in production",
        )


@router.post("/demo/scenario")
def load_demo_scenario(
    payload: DemoScenarioRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("demo_control")),
):
    _ensure_demo_allowed()
    res = inject_demo_scenario(db, payload.scenario)
    record_audit_log(
        db,
        user=current_user,
        action="LOAD_DEMO_SCENARIO",
        resource_type="demo",
        resource_id=payload.scenario,
        details=res["title"],
    )
    db.commit()
    return res


@router.post("/demo/run-all")
def run_all_detectors(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("demo_control")),
):
    _ensure_demo_allowed()
    res = run_full_pipeline(db)
    record_audit_log(
        db,
        user=current_user,
        action="RUN_FULL_PIPELINE",
        resource_type="engine",
        resource_id="all_modules",
        details="Executed UPI, Mule Network, ATO, and Cross-Module Correlation",
    )
    db.commit()
    return res


@router.post("/demo/reset")
def reset_demo_environment(
    payload: DemoResetRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("demo_control")),
):
    _ensure_demo_allowed()
    if payload.confirm != "RESET":
        raise HTTPException(status_code=400, detail="Confirmation token 'RESET' required")
    res = seed_baseline_dataset(db, run_detection=True)
    record_audit_log(
        db,
        user=current_user,
        action="RESET_DEMO_DATA",
        resource_type="demo",
        resource_id="baseline",
        details=f"Re-seeded {res['accounts']} accounts and {res['transactions']} transactions",
    )
    db.commit()
    return {"status": "reset_complete", **res}


@router.get("/audit-logs")
def get_audit_logs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("audit_logs")),
):
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(60).all()
    return [
        {
            "id": l.id,
            "username": l.username,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "timestamp": l.timestamp.isoformat(),
        }
        for l in logs
    ]
