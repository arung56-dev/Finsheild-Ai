from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Account, FraudAlert, Transaction, User
from app.services.mule_network_detection import (
    analyze_mule_network,
    get_network_graph_payload,
    trace_account_flow,
)
from app.utils.security import record_audit_log, require_permission

router = APIRouter(prefix="/api/mule", tags=["Money Mule Network Detection"])


@router.get("/graph")
def get_network_graph(
    min_risk: float = Query(default=0.0, ge=0.0, le=100.0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    return get_network_graph_payload(db, min_risk=min_risk)


@router.get("/accounts/{account_id}")
def inspect_network_account(
    account_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

    txs = (
        db.query(Transaction)
        .filter(
            (Transaction.sender_account_id == account_id) | (Transaction.receiver_account_id == account_id)
        )
        .order_by(Transaction.timestamp.desc())
        .all()
    )
    incoming = [t for t in txs if t.receiver_account_id == account_id]
    outgoing = [t for t in txs if t.sender_account_id == account_id]
    counterparties = {t.sender_account_id for t in incoming} | {t.receiver_account_id for t in outgoing}
    suspicious_tx_count = sum(1 for t in txs if t.is_flagged)

    alerts = (
        db.query(FraudAlert)
        .filter(FraudAlert.account_id == account_id)
        .order_by(FraudAlert.detected_at.desc())
        .all()
    )

    graph_payload = get_network_graph_payload(db, min_risk=0.0)
    node_meta = next((n for n in graph_payload["nodes"] if n["id"] == account_id), None)

    return {
        "account": {
            "id": acc.id,
            "holder_name": acc.holder_name,
            "upi_id": acc.upi_id,
            "account_type": acc.account_type,
            "home_location": acc.home_location,
            "status": acc.status,
            "risk_score": acc.risk_score,
            "risk_level": acc.risk_level,
            "is_simulated": acc.is_simulated,
        },
        "activity_summary": {
            "total_incoming_amount": round(sum(t.amount for t in incoming), 2),
            "total_outgoing_amount": round(sum(t.amount for t in outgoing), 2),
            "incoming_count": len(incoming),
            "outgoing_count": len(outgoing),
            "connected_accounts_count": len(counterparties),
            "suspicious_transaction_count": suspicious_tx_count,
            "degree_centrality": node_meta["degree_centrality"] if node_meta else 0.0,
            "betweenness_centrality": node_meta["betweenness_centrality"] if node_meta else 0.0,
            "cluster_id": node_meta["cluster_id"] if node_meta else None,
            "rapid_forward_count": node_meta["rapid_forward_count"] if node_meta else 0,
            "cycle_count": node_meta["cycle_count"] if node_meta else 0,
        },
        "related_alerts": [
            {
                "id": a.id,
                "module": a.module,
                "title": a.title,
                "severity": a.severity,
                "risk_score": a.risk_score,
                "status": a.status,
                "detected_at": a.detected_at.isoformat(),
            }
            for a in alerts
        ],
        "transaction_history": [
            {
                "id": t.id,
                "direction": "IN" if t.receiver_account_id == account_id else "OUT",
                "counterparty": (
                    t.sender_account_id if t.receiver_account_id == account_id else t.receiver_account_id
                ),
                "amount": t.amount,
                "timestamp": t.timestamp.isoformat(),
                "risk_score": t.risk_score,
                "risk_level": t.risk_level,
                "is_flagged": t.is_flagged,
            }
            for t in txs[:30]
        ],
    }


@router.get("/accounts/{account_id}/trace")
def trace_flow(
    account_id: str,
    max_depth: int = Query(default=3, ge=1, le=5),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
    return trace_account_flow(db, account_id, max_depth=max_depth)


@router.post("/analyze")
def run_mule_analysis(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    res = analyze_mule_network(db)
    record_audit_log(
        db,
        user=current_user,
        action="RUN_MULE_DETECTION",
        resource_type="module",
        resource_id="money_mule",
        details=f"Clusters detected: {len(res['clusters'])}, flagged accounts: {res['flagged_accounts']}",
    )
    db.commit()
    return {
        "nodes": res["nodes"],
        "edges": res["edges"],
        "clusters": res["clusters"],
        "flagged_accounts": res["flagged_accounts"],
    }
