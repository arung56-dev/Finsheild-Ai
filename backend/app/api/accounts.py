import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Account,
    AccountRelationship,
    Device,
    FraudAlert,
    Investigation,
    LoginEvent,
    MuleCluster,
    Transaction,
    User,
)
from app.utils.security import require_permission

router = APIRouter(prefix="/api/accounts", tags=["Accounts & Customer 360"])


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("")
def list_accounts(
    search: Optional[str] = Query(default=None),
    visibility: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    query = db.query(Account)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Account.id.ilike(pat),
                Account.holder_name.ilike(pat),
                Account.upi_id.ilike(pat),
                Account.home_location.ilike(pat),
            )
        )
    if visibility:
        query = query.filter(Account.visibility == visibility)
    if risk_level:
        query = query.filter(Account.risk_level == risk_level)

    total = query.count()
    items = (
        query.order_by(Account.risk_score.desc(), Account.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
        "items": [
            {
                "id": a.id,
                "holder_name": a.holder_name,
                "upi_id": a.upi_id,
                "account_type": a.account_type,
                "home_location": a.home_location,
                "risk_score": a.risk_score,
                "risk_level": a.risk_level,
                "status": a.status,
                "visibility": getattr(a, "visibility", "full"),
                "bank_code": getattr(a, "bank_code", None),
                "data_source": getattr(a, "data_source", "simulated"),
                "is_simulated": a.is_simulated,
            }
            for a in items
        ],
    }


@router.get("/{account_id}/360")
def get_account_360(
    account_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found.")

    devices = db.query(Device).filter(Device.account_id == account_id).order_by(Device.last_seen.desc()).all()
    logins = (
        db.query(LoginEvent)
        .filter(LoginEvent.account_id == account_id)
        .order_by(LoginEvent.timestamp.desc())
        .limit(20)
        .all()
    )
    txs = (
        db.query(Transaction)
        .filter(
            or_(Transaction.sender_account_id == account_id, Transaction.receiver_account_id == account_id)
        )
        .order_by(Transaction.timestamp.desc())
        .limit(50)
        .all()
    )
    alerts = (
        db.query(FraudAlert)
        .filter(FraudAlert.account_id == account_id)
        .order_by(FraudAlert.detected_at.desc())
        .limit(20)
        .all()
    )
    invs = (
        db.query(Investigation)
        .filter(
            or_(
                Investigation.primary_account_id == account_id,
                Investigation.related_account_ids_json.ilike(f"%{account_id}%"),
            )
        )
        .order_by(Investigation.overall_risk_score.desc())
        .all()
    )

    rels = (
        db.query(AccountRelationship)
        .filter(
            or_(
                AccountRelationship.source_account_id == account_id,
                AccountRelationship.target_account_id == account_id,
            )
        )
        .all()
    )

    # Top counterparties from recent transactions
    cp_stats: dict[str, dict] = defaultdict(
        lambda: {"account_id": "", "sent_count": 0, "sent_amount": 0.0, "recv_count": 0, "recv_amount": 0.0}
    )
    peer_ids: set[str] = {account_id}
    for t in txs:
        if t.sender_account_id == account_id:
            pid = t.receiver_account_id
            cp_stats[pid]["account_id"] = pid
            cp_stats[pid]["sent_count"] += 1
            cp_stats[pid]["sent_amount"] += float(t.amount)
        else:
            pid = t.sender_account_id
            cp_stats[pid]["account_id"] = pid
            cp_stats[pid]["recv_count"] += 1
            cp_stats[pid]["recv_amount"] += float(t.amount)
        peer_ids.add(pid)
    for r in rels:
        peer_ids.add(r.source_account_id)
        peer_ids.add(r.target_account_id)

    peer_accounts = {a.id: a for a in db.query(Account).filter(Account.id.in_(peer_ids)).all()}
    top_counterparties = sorted(
        [
            {
                "account_id": pid,
                "holder_name": peer_accounts[pid].holder_name if pid in peer_accounts else "Unknown",
                "visibility": getattr(peer_accounts.get(pid), "visibility", "full"),
                "bank_code": getattr(peer_accounts.get(pid), "bank_code", None),
                "sent_count": s["sent_count"],
                "sent_amount": round(s["sent_amount"], 2),
                "recv_count": s["recv_count"],
                "recv_amount": round(s["recv_amount"], 2),
                "total_volume": round(s["sent_amount"] + s["recv_amount"], 2),
            }
            for pid, s in cp_stats.items()
        ],
        key=lambda x: x["total_volume"],
        reverse=True,
    )[:10]

    # Build 1-hop mini graph
    mini_nodes = [
        {
            "id": a.id,
            "holder_name": a.holder_name,
            "account_type": a.account_type,
            "visibility": getattr(a, "visibility", "full"),
            "risk_score": a.risk_score,
            "risk_level": a.risk_level,
            "is_primary": a.id == account_id,
        }
        for a in peer_accounts.values()
    ]
    edge_map: dict[tuple[str, str], dict] = {}
    for r in rels:
        edge_map[(r.source_account_id, r.target_account_id)] = {
            "source": r.source_account_id,
            "target": r.target_account_id,
            "tx_count": r.tx_count,
            "total_amount": r.total_amount,
            "risk_score": r.relationship_risk_score,
            "tags": json.loads(r.pattern_tags_json),
        }
    if not edge_map:
        for t in txs:
            k = (t.sender_account_id, t.receiver_account_id)
            if k not in edge_map:
                edge_map[k] = {
                    "source": t.sender_account_id,
                    "target": t.receiver_account_id,
                    "tx_count": 0,
                    "total_amount": 0.0,
                    "risk_score": t.risk_score,
                    "tags": ["flagged_tx"] if t.is_flagged else [],
                }
            edge_map[k]["tx_count"] += 1
            edge_map[k]["total_amount"] = round(edge_map[k]["total_amount"] + float(t.amount), 2)

    clusters = [
        {
            "id": c.id,
            "cluster_name": c.cluster_name,
            "network_risk_score": c.network_risk_score,
            "risk_level": c.risk_level,
        }
        for c in db.query(MuleCluster).all()
        if account_id in json.loads(c.account_ids_json)
    ]

    return {
        "account": {
            "id": acc.id,
            "holder_name": acc.holder_name,
            "upi_id": acc.upi_id,
            "account_type": acc.account_type,
            "home_location": acc.home_location,
            "avg_monthly_tx_amount": acc.avg_monthly_tx_amount,
            "avg_tx_frequency": acc.avg_tx_frequency,
            "usual_active_hours": acc.usual_active_hours,
            "risk_score": acc.risk_score,
            "risk_level": acc.risk_level,
            "status": acc.status,
            "visibility": getattr(acc, "visibility", "full"),
            "bank_code": getattr(acc, "bank_code", None),
            "ifsc_prefix": getattr(acc, "ifsc_prefix", None),
            "data_source": getattr(acc, "data_source", "simulated"),
            "is_simulated": acc.is_simulated,
            "created_at": _utc(acc.created_at).isoformat(),
        },
        "devices": [
            {
                "id": d.id,
                "device_fingerprint": d.device_fingerprint,
                "device_name": d.device_name,
                "os": d.os,
                "browser": d.browser,
                "is_trusted": d.is_trusted,
                "last_seen": _utc(d.last_seen).isoformat(),
            }
            for d in devices
        ],
        "login_history": [
            {
                "id": l.id,
                "timestamp": _utc(l.timestamp).isoformat(),
                "device_name": l.device_name,
                "device_fingerprint": l.device_fingerprint,
                "approx_location": l.approx_location,
                "login_status": l.login_status,
                "risk_score": l.risk_score,
                "risk_level": l.risk_level,
                "is_suspicious": l.is_suspicious,
            }
            for l in logins
        ],
        "recent_transactions": [
            {
                "id": t.id,
                "sender_account_id": t.sender_account_id,
                "receiver_account_id": t.receiver_account_id,
                "direction": "outbound" if t.sender_account_id == account_id else "inbound",
                "amount": t.amount,
                "timestamp": _utc(t.timestamp).isoformat(),
                "tx_type": t.tx_type,
                "risk_score": t.risk_score,
                "risk_level": t.risk_level,
                "is_flagged": t.is_flagged,
                "data_source": getattr(t, "data_source", "simulated"),
            }
            for t in txs[:25]
        ],
        "top_counterparties": top_counterparties,
        "alerts": [
            {
                "id": a.id,
                "module": a.module,
                "title": a.title,
                "severity": a.severity,
                "risk_score": a.risk_score,
                "status": a.status,
                "detected_at": _utc(a.detected_at).isoformat(),
            }
            for a in alerts
        ],
        "investigations": [
            {
                "id": i.id,
                "incident_title": i.incident_title,
                "overall_risk_score": i.overall_risk_score,
                "risk_level": i.risk_level,
                "status": i.status,
                "modules_involved": json.loads(i.modules_involved_json),
            }
            for i in invs
        ],
        "clusters": clusters,
        "mini_graph": {
            "nodes": mini_nodes,
            "edges": list(edge_map.values()),
        },
    }
