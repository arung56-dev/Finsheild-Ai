import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.entities import (
    Account,
    Investigation,
    InvestigationEvidence,
    InvestigatorNote,
    LoginEvent,
    MuleCluster,
    Transaction,
    User,
)
from app.utils.security import record_audit_log


def serialize_investigation(
    inv: Investigation, include_details: bool = False, db: Optional[Session] = None
) -> dict[str, Any]:
    data = {
        "id": inv.id,
        "incident_title": inv.incident_title,
        "primary_account_id": inv.primary_account_id,
        "related_account_ids": json.loads(inv.related_account_ids_json),
        "modules_involved": json.loads(inv.modules_involved_json),
        "overall_risk_score": inv.overall_risk_score,
        "risk_level": inv.risk_level,
        "confidence": inv.confidence,
        "correlation_score": inv.correlation_score,
        "status": inv.status,
        "decision_summary": inv.decision_summary,
        "summary_text": inv.summary_text,
        "scenario_tag": inv.scenario_tag,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
    }
    if include_details and db is not None:
        related_ids = data["related_account_ids"]
        accounts = db.query(Account).filter(Account.id.in_(related_ids)).all() if related_ids else []
        evidences = (
            db.query(InvestigationEvidence).filter(InvestigationEvidence.investigation_id == inv.id).all()
        )
        notes = (
            db.query(InvestigatorNote)
            .filter(InvestigatorNote.investigation_id == inv.id)
            .order_by(InvestigatorNote.created_at.desc())
            .all()
        )
        tx_refs = [e.reference_id for e in evidences if e.evidence_type == "transaction"]
        login_refs = [e.reference_id for e in evidences if e.evidence_type == "login_event"]
        clu_refs = [e.reference_id for e in evidences if e.evidence_type == "network_cluster"]

        txs = db.query(Transaction).filter(Transaction.id.in_(tx_refs)).all() if tx_refs else []
        logins = db.query(LoginEvent).filter(LoginEvent.id.in_(login_refs)).all() if login_refs else []
        clusters = db.query(MuleCluster).filter(MuleCluster.id.in_(clu_refs)).all() if clu_refs else []

        data.update(
            {
                "explanation": json.loads(inv.explanation_json),
                "timeline": json.loads(inv.timeline_json),
                "recommended_steps": json.loads(inv.recommended_steps_json),
                "accounts": [
                    {
                        "id": a.id,
                        "holder_name": a.holder_name,
                        "upi_id": a.upi_id,
                        "account_type": a.account_type,
                        "home_location": a.home_location,
                        "status": a.status,
                        "risk_score": a.risk_score,
                        "risk_level": a.risk_level,
                    }
                    for a in accounts
                ],
                "evidences": [
                    {
                        "id": e.id,
                        "module": e.module,
                        "evidence_type": e.evidence_type,
                        "reference_id": e.reference_id,
                        "description": e.description,
                        "severity": e.severity,
                        "signal_weight": e.signal_weight,
                        "reliability_score": e.reliability_score,
                        "data": json.loads(e.evidence_data_json),
                    }
                    for e in evidences
                ],
                "transactions": [
                    {
                        "id": t.id,
                        "sender_account_id": t.sender_account_id,
                        "receiver_account_id": t.receiver_account_id,
                        "amount": t.amount,
                        "timestamp": t.timestamp.isoformat(),
                        "tx_type": t.tx_type,
                        "status": t.status,
                        "risk_score": t.risk_score,
                        "risk_level": t.risk_level,
                        "is_flagged": t.is_flagged,
                    }
                    for t in txs
                ],
                "login_events": [
                    {
                        "id": l.id,
                        "account_id": l.account_id,
                        "timestamp": l.timestamp.isoformat(),
                        "device_name": l.device_name,
                        "browser": l.browser,
                        "ip_address": l.ip_address,
                        "approx_location": l.approx_location,
                        "login_status": l.login_status,
                        "auth_method": l.auth_method,
                        "risk_score": l.risk_score,
                        "risk_level": l.risk_level,
                    }
                    for l in logins
                ],
                "clusters": [
                    {
                        "id": c.id,
                        "cluster_name": c.cluster_name,
                        "network_risk_score": c.network_risk_score,
                        "risk_level": c.risk_level,
                        "account_ids": json.loads(c.account_ids_json),
                        "patterns": json.loads(c.detected_patterns_json),
                    }
                    for c in clusters
                ],
                "notes": [
                    {
                        "id": n.id,
                        "author_name": n.author_name,
                        "note_text": n.note_text,
                        "decision_tag": n.decision_tag,
                        "created_at": n.created_at.isoformat(),
                    }
                    for n in notes
                ],
            }
        )
    return data


def update_investigation_status(
    db: Session,
    investigation: Investigation,
    new_status: str,
    decision_summary: Optional[str],
    user: User,
) -> Investigation:
    old_status = investigation.status
    investigation.status = new_status
    if decision_summary is not None:
        investigation.decision_summary = decision_summary
    record_audit_log(
        db,
        user=user,
        action="UPDATE_INVESTIGATION_STATUS",
        resource_type="investigation",
        resource_id=investigation.id,
        details=f"Status changed from '{old_status}' to '{new_status}'. Decision: {decision_summary or 'N/A'}",
    )
    db.commit()
    db.refresh(investigation)
    return investigation


def add_investigator_note(
    db: Session,
    investigation: Investigation,
    note_text: str,
    decision_tag: Optional[str],
    user: User,
) -> InvestigatorNote:
    note = InvestigatorNote(
        investigation_id=investigation.id,
        author_id=user.id,
        author_name=user.full_name,
        note_text=note_text,
        decision_tag=decision_tag,
    )
    db.add(note)
    record_audit_log(
        db,
        user=user,
        action="ADD_INVESTIGATOR_NOTE",
        resource_type="investigation",
        resource_id=investigation.id,
        details=f"Added note (tag={decision_tag or 'none'})",
    )
    db.commit()
    db.refresh(note)
    return note
