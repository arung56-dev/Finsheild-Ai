import csv
import io
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Investigation, User
from app.schemas.common import InvestigationStatusUpdate, InvestigatorNoteCreate
from app.services.fraud_correlation import run_cross_module_correlation
from app.services.investigation_service import (
    add_investigator_note,
    serialize_investigation,
    update_investigation_status,
)
from app.services.report_service import generate_investigation_pdf
from app.utils.csv_safety import sanitize_csv_cell
from app.utils.security import get_user_permissions, record_audit_log, require_permission

router = APIRouter(prefix="/api", tags=["Investigations & Correlation"])


@router.get("/investigations")
def list_investigations(
    search: Optional[str] = Query(default=None),
    module: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    invs = db.query(Investigation).all()

    if search:
        q = search.strip().lower()
        invs = [
            i
            for i in invs
            if q in i.id.lower()
            or q in i.primary_account_id.lower()
            or q in i.incident_title.lower()
            or q in i.related_account_ids_json.lower()
        ]
    if module:
        invs = [i for i in invs if module in json.loads(i.modules_involved_json)]
    if risk_level:
        invs = [i for i in invs if i.risk_level == risk_level]
    if status:
        invs = [i for i in invs if i.status == status]

    invs.sort(key=lambda i: (i.overall_risk_score, i.created_at), reverse=(sort_dir == "desc"))
    return {
        "total": len(invs),
        "items": [serialize_investigation(i, include_details=False) for i in invs],
    }


@router.get("/investigations/export")
def export_investigations_csv(
    search: Optional[str] = Query(default=None),
    module: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    invs = db.query(Investigation).order_by(Investigation.overall_risk_score.desc()).all()
    if search:
        q = search.strip().lower()
        invs = [
            i
            for i in invs
            if q in i.id.lower()
            or q in i.primary_account_id.lower()
            or q in i.incident_title.lower()
            or q in i.related_account_ids_json.lower()
        ]
    if module:
        invs = [i for i in invs if module in json.loads(i.modules_involved_json)]
    if risk_level:
        invs = [i for i in invs if i.risk_level == risk_level]
    if status:
        invs = [i for i in invs if i.status == status]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "incident_title",
            "primary_account_id",
            "modules_involved",
            "overall_risk_score",
            "risk_level",
            "correlation_score",
            "confidence",
            "status",
            "created_at",
        ]
    )
    for i in invs:
        row = [
            i.id,
            i.incident_title,
            i.primary_account_id,
            "|".join(json.loads(i.modules_involved_json)),
            i.overall_risk_score,
            i.risk_level,
            i.correlation_score,
            i.confidence,
            i.status,
            i.created_at.isoformat() if i.created_at else "",
        ]
        writer.writerow([sanitize_csv_cell(cell) for cell in row])

    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="investigations_export.csv"'},
    )


@router.get("/investigations/{inv_id}")
def get_investigation_detail(
    inv_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail=f"Investigation {inv_id} not found")
    return serialize_investigation(inv, include_details=True, db=db)


@router.patch("/investigations/{inv_id}/status")
def patch_investigation_status(
    inv_id: str,
    payload: InvestigationStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("investigate")),
):
    perms = get_user_permissions(db, current_user)
    if payload.status == "Escalated" and "escalate" not in perms:
        raise HTTPException(status_code=403, detail="Permission 'escalate' required")
    if payload.status in ("Resolved", "False Positive") and "resolve" not in perms:
        raise HTTPException(status_code=403, detail="Permission 'resolve' required")

    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail=f"Investigation {inv_id} not found")
    updated = update_investigation_status(db, inv, payload.status, payload.decision_summary, current_user)
    return serialize_investigation(updated, include_details=True, db=db)


@router.post("/investigations/{inv_id}/notes")
def create_investigation_note(
    inv_id: str,
    payload: InvestigatorNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("notes")),
):
    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail=f"Investigation {inv_id} not found")
    note = add_investigator_note(db, inv, payload.note_text, payload.decision_tag, current_user)
    return {
        "id": note.id,
        "investigation_id": note.investigation_id,
        "author_name": note.author_name,
        "note_text": note.note_text,
        "decision_tag": note.decision_tag,
        "created_at": note.created_at.isoformat(),
    }


@router.get("/investigations/{inv_id}/report/pdf")
def download_investigation_pdf(
    inv_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail=f"Investigation {inv_id} not found")
    inv_data = serialize_investigation(inv, include_details=True, db=db)
    pdf_bytes = generate_investigation_pdf(inv_data)

    record_audit_log(
        db,
        user=current_user,
        action="EXPORT_PDF_REPORT",
        resource_type="investigation",
        resource_id=inv.id,
        details=f"Downloaded PDF investigation dossier ({len(pdf_bytes)} bytes)",
    )
    db.commit()

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=FinShield_Report_{inv.id}.pdf"},
    )


@router.post("/correlation/run")
def trigger_correlation_engine(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    res = run_cross_module_correlation(db, preserve_existing_notes=True)
    record_audit_log(
        db,
        user=current_user,
        action="RUN_CORRELATION_ENGINE",
        resource_type="engine",
        resource_id="cross_module",
        details=f"Investigations={res['total_investigations']}, CrossModule={res['cross_module_incidents']}",
    )
    db.commit()
    return res
