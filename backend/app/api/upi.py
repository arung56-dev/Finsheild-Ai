import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session
from ulid import ULID

from app.database import get_db
from app.detection_config import get_detection_config
from app.ml.upi_model import get_persisted_model_info
from app.models.entities import Account, FraudAlert, Transaction, User
from app.schemas.common import TransactionCreate
from app.services.account_stub import resolve_or_create_account_stub
from app.services.fraud_correlation import run_cross_module_correlation
from app.services.mule_network_detection import analyze_neighborhood
from app.services.transaction_detection import (
    analyze_single_transaction,
    retrain_upi_model,
    run_upi_detection_all,
)
from app.utils.security import record_audit_log, require_permission
from app.utils.stats_cache import get_or_compute_tx_stats, invalidate_tx_stats_cache

router = APIRouter(prefix="/api/upi", tags=["UPI Fraud Detection"])


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/transactions")
def list_transactions(
    search: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    flagged_only: bool = Query(default=False),
    tx_type: Optional[str] = Query(default=None),
    sort_by: str = Query(default="timestamp", pattern="^(timestamp|amount|risk_score)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    max_ts = db.query(func.max(Transaction.timestamp)).scalar()
    watermark = str(_utc(max_ts).isoformat()) if max_ts is not None else "empty"
    bind_url = str(db.get_bind().url)

    def _compute_analytics():
        risk_agg_rows = (
            db.query(
                Transaction.risk_level,
                func.count(Transaction.id),
                func.coalesce(func.sum(Transaction.amount), 0.0),
                func.coalesce(func.sum(case((Transaction.is_flagged.is_(True), 1), else_=0)), 0),
            )
            .group_by(Transaction.risk_level)
            .all()
        )
        r_dist = {"Low": 0, "Medium": 0, "High": 0, "Critical": 0}
        t_cnt = 0
        t_val = 0.0
        f_cnt = 0
        for lvl, cnt, val, flg in risk_agg_rows:
            c_int = int(cnt or 0)
            t_cnt += c_int
            t_val += float(val or 0.0)
            f_cnt += int(flg or 0)
            if lvl in r_dist:
                r_dist[lvl] = c_int
        t_val = round(t_val, 2)

        date_expr = func.date(Transaction.timestamp)
        trend_q = db.query(
            date_expr.label("d"),
            func.count(Transaction.id),
            func.coalesce(func.sum(case((Transaction.is_flagged.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(Transaction.amount), 0.0),
        )
        if max_ts is not None:
            trend_q = trend_q.filter(Transaction.timestamp >= _utc(max_ts) - timedelta(days=14))
        trend_rows = trend_q.group_by(date_expr).order_by(date_expr.asc()).all()
        v_trend = [
            {
                "date": str(r[0]),
                "count": int(r[1]),
                "flagged": int(r[2]),
                "amount": round(float(r[3]), 2),
            }
            for r in trend_rows
        ]
        return t_cnt, t_val, f_cnt, r_dist, v_trend

    total_count, total_value, flagged_count, risk_dist, volume_trend = get_or_compute_tx_stats(
        f"upi_analytics:{bind_url}", watermark, _compute_analytics
    )

    # Server-side SQL WHERE / ORDER BY / LIMIT / OFFSET
    query = db.query(Transaction)
    has_filter = False
    if search and search.strip():
        has_filter = True
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Transaction.id.ilike(pattern),
                Transaction.sender_account_id.ilike(pattern),
                Transaction.receiver_account_id.ilike(pattern),
                Transaction.notes.ilike(pattern),
            )
        )
    if risk_level:
        has_filter = True
        query = query.filter(Transaction.risk_level == risk_level)
    if flagged_only:
        has_filter = True
        query = query.filter(Transaction.is_flagged.is_(True))
    if tx_type:
        has_filter = True
        query = query.filter(Transaction.tx_type == tx_type)

    total_filtered = query.count() if has_filter else total_count

    sort_col = {
        "amount": Transaction.amount,
        "risk_score": Transaction.risk_score,
        "timestamp": Transaction.timestamp,
    }[sort_by]
    query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())

    offset = (page - 1) * page_size
    page_items = query.offset(offset).limit(page_size).all()

    return {
        "analytics": {
            "total_transactions": total_count,
            "total_value": total_value,
            "flagged_transactions": flagged_count,
            "risk_distribution": [{"level": k, "count": v} for k, v in risk_dist.items()],
            "volume_trend": volume_trend,
        },
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total_filtered,
            "total_pages": max(1, (total_filtered + page_size - 1) // page_size),
        },
        "items": [
            {
                "id": t.id,
                "sender_account_id": t.sender_account_id,
                "receiver_account_id": t.receiver_account_id,
                "amount": t.amount,
                "currency": t.currency,
                "timestamp": _utc(t.timestamp).isoformat(),
                "tx_type": t.tx_type,
                "status": t.status,
                "channel": t.channel,
                "location": t.location,
                "risk_score": t.risk_score,
                "risk_level": t.risk_level,
                "confidence": t.confidence,
                "ml_anomaly_score": t.ml_anomaly_score,
                "rule_score": t.rule_score,
                "is_flagged": t.is_flagged,
                "data_source": getattr(t, "data_source", "simulated"),
                "is_simulated": t.is_simulated,
            }
            for t in page_items
        ],
    }


@router.get("/transactions/{tx_id}")
def get_transaction_detail(
    tx_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    tx = db.query(Transaction).filter(Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail=f"Transaction {tx_id} not found")

    sender = db.query(Account).filter(Account.id == tx.sender_account_id).first()
    receiver = db.query(Account).filter(Account.id == tx.receiver_account_id).first()

    related_txs = (
        db.query(Transaction)
        .filter(
            (Transaction.sender_account_id == tx.sender_account_id)
            | (Transaction.receiver_account_id == tx.receiver_account_id)
        )
        .order_by(Transaction.timestamp.desc())
        .limit(12)
        .all()
    )
    related_alerts = (
        db.query(FraudAlert)
        .filter(FraudAlert.account_id.in_([tx.sender_account_id, tx.receiver_account_id]))
        .order_by(FraudAlert.detected_at.desc())
        .limit(10)
        .all()
    )

    timeline = [
        {
            "timestamp": _utc(rt.timestamp).isoformat(),
            "tx_id": rt.id,
            "summary": f"{rt.sender_account_id} -> {rt.receiver_account_id} | INR {rt.amount:,.2f} ({rt.risk_level})",
            "is_current": rt.id == tx.id,
            "is_flagged": rt.is_flagged,
        }
        for rt in sorted(related_txs, key=lambda x: _utc(x.timestamp))
    ]

    return {
        "transaction": {
            "id": tx.id,
            "sender_account_id": tx.sender_account_id,
            "receiver_account_id": tx.receiver_account_id,
            "amount": tx.amount,
            "currency": tx.currency,
            "timestamp": _utc(tx.timestamp).isoformat(),
            "tx_type": tx.tx_type,
            "status": tx.status,
            "channel": tx.channel,
            "location": tx.location,
            "device_fingerprint": tx.device_fingerprint,
            "notes": tx.notes,
            "risk_score": tx.risk_score,
            "risk_level": tx.risk_level,
            "confidence": tx.confidence,
            "ml_anomaly_score": tx.ml_anomaly_score,
            "rule_score": tx.rule_score,
            "is_flagged": tx.is_flagged,
            "data_source": getattr(tx, "data_source", "simulated"),
            "is_simulated": tx.is_simulated,
            "explanation": json.loads(tx.explanation_json) if tx.explanation_json else {},
        },
        "sender": (
            {
                "id": sender.id,
                "holder_name": sender.holder_name,
                "upi_id": sender.upi_id,
                "home_location": sender.home_location,
                "avg_monthly_tx_amount": sender.avg_monthly_tx_amount,
                "visibility": getattr(sender, "visibility", "full"),
                "bank_code": getattr(sender, "bank_code", None),
                "risk_score": sender.risk_score,
                "risk_level": sender.risk_level,
            }
            if sender
            else None
        ),
        "receiver": (
            {
                "id": receiver.id,
                "holder_name": receiver.holder_name,
                "upi_id": receiver.upi_id,
                "home_location": receiver.home_location,
                "status": receiver.status,
                "visibility": getattr(receiver, "visibility", "full"),
                "bank_code": getattr(receiver, "bank_code", None),
                "risk_score": receiver.risk_score,
                "risk_level": receiver.risk_level,
            }
            if receiver
            else None
        ),
        "related_alerts": [
            {
                "id": a.id,
                "module": a.module,
                "account_id": a.account_id,
                "title": a.title,
                "severity": a.severity,
                "status": a.status,
                "detected_at": _utc(a.detected_at).isoformat(),
            }
            for a in related_alerts
        ],
        "timeline": timeline,
    }


@router.post("/transactions", status_code=status.HTTP_201_CREATED)
def ingest_and_analyze_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    if payload.sender_account_id.strip().lower() == payload.receiver_account_id.strip().lower():
        raise HTTPException(status_code=400, detail="Sender and receiver accounts must be distinct")

    sender, sender_stubbed = resolve_or_create_account_stub(
        db,
        payload.sender_account_id,
        data_source=payload.data_source,
        is_simulated=payload.is_simulated,
    )
    receiver, receiver_stubbed = resolve_or_create_account_stub(
        db,
        payload.receiver_account_id,
        bank_code=payload.bank_code,
        ifsc_prefix=payload.ifsc_prefix,
        data_source=payload.data_source,
        is_simulated=payload.is_simulated,
    )
    if sender.id == receiver.id:
        raise HTTPException(status_code=400, detail="Sender and receiver accounts must be distinct")

    cfg = get_detection_config().upi
    ts = _utc(payload.timestamp) if payload.timestamp else datetime.now(timezone.utc)
    dup = (
        db.query(Transaction)
        .filter(
            Transaction.sender_account_id == sender.id,
            Transaction.receiver_account_id == receiver.id,
            Transaction.amount == payload.amount,
        )
        .order_by(Transaction.timestamp.desc())
        .first()
    )
    if dup and abs((_utc(dup.timestamp) - ts).total_seconds()) <= cfg.duplicate_window_seconds:
        raise HTTPException(status_code=409, detail="Duplicate transaction detected within 5-second window")

    tx_id = f"TXN-{ULID()}"
    tx = Transaction(
        id=tx_id,
        sender_account_id=sender.id,
        receiver_account_id=receiver.id,
        amount=payload.amount,
        timestamp=ts,
        tx_type=payload.tx_type,
        channel=payload.channel,
        location=payload.location,
        device_fingerprint=payload.device_fingerprint or f"FP-TRUST-{sender.id}",
        notes=payload.notes or "Transaction ingested via console",
        data_source=payload.data_source,
        is_simulated=payload.is_simulated,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    result = analyze_single_transaction(db, tx)
    result["sender_stub_created"] = sender_stubbed
    result["receiver_stub_created"] = receiver_stubbed
    if result["is_flagged"]:
        analyze_neighborhood(db, sender.id, receiver.id)
        run_cross_module_correlation(db, preserve_existing_notes=True)

    record_audit_log(
        db,
        user=current_user,
        action="INGEST_TRANSACTION",
        resource_type="transaction",
        resource_id=tx.id,
        details=f"Amount INR {tx.amount:.2f} {tx.sender_account_id}->{tx.receiver_account_id} (risk={result['risk_score']})",
    )
    db.commit()
    invalidate_tx_stats_cache()
    return result


@router.post("/analyze")
def trigger_upi_analysis(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    res = run_upi_detection_all(db)
    record_audit_log(
        db,
        user=current_user,
        action="RUN_UPI_DETECTION",
        resource_type="module",
        resource_id="upi_fraud",
        details=str(res),
    )
    db.commit()
    invalidate_tx_stats_cache()
    return res


@router.get("/model-info")
def upi_model_info(current_user: User = Depends(require_permission("read"))):
    return get_persisted_model_info()


@router.post("/retrain")
def retrain_upi_detector(
    training_mode: str = Query(default="rule_filtered", pattern="^(unsupervised|rule_filtered)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("demo_control")),
):
    meta = retrain_upi_model(db, training_mode=training_mode)
    record_audit_log(
        db,
        user=current_user,
        action="RETRAIN_UPI_MODEL",
        resource_type="ml_model",
        resource_id=meta.get("version", "unknown"),
        details=f"mode={training_mode}, samples={meta.get('sample_count')}",
    )
    db.commit()
    return meta
