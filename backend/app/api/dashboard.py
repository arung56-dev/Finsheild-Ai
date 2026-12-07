import csv
import io
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.database import get_alembic_revision_status, get_db
from app.detection_config import get_detection_config
from app.ml.upi_model import evaluate_upi_detector, get_persisted_model_info
from app.models.entities import Account, FraudAlert, Investigation, LoginEvent, MuleCluster, Transaction, User
from app.services.synthetic_data import build_labeled_evaluation_dataset
from app.services.transaction_detection import run_heldout_db_evaluation
from app.utils.csv_safety import sanitize_csv_cell
from app.utils.security import require_permission
from app.utils.stats_cache import get_or_compute_tx_stats

router = APIRouter(prefix="/api", tags=["Dashboard & Analytics"])


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/dashboard/overview")
def dashboard_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    max_ts = db.query(func.max(Transaction.timestamp)).scalar()
    watermark = str(_utc(max_ts).isoformat()) if max_ts is not None else "empty"
    bind_url = str(db.get_bind().url)

    def _compute_overview_aggs():
        risk_agg_rows = (
            db.query(
                Transaction.risk_level,
                func.count(Transaction.id),
                func.coalesce(func.sum(Transaction.amount), 0.0),
                func.coalesce(func.sum(case((Transaction.is_flagged.is_(True), 1), else_=0)), 0),
                func.coalesce(func.sum(case((Transaction.is_simulated.is_(True), 1), else_=0)), 0),
            )
            .group_by(Transaction.risk_level)
            .all()
        )
        r_dist = {"Low": 0, "Medium": 0, "High": 0, "Critical": 0}
        t_tx = 0
        t_val = 0.0
        f_tx = 0
        s_tx = 0
        for lvl, cnt, val, flg, sim in risk_agg_rows:
            c_int = int(cnt or 0)
            t_tx += c_int
            t_val += float(val or 0.0)
            f_tx += int(flg or 0)
            s_tx += int(sim or 0)
            if lvl in r_dist:
                r_dist[lvl] = c_int
        t_val = round(t_val, 2)
        i_tx = t_tx - s_tx

        t_accounts = int(db.query(func.count(Account.id)).scalar() or 0)
        non_full_rows = db.query(Account.id, Account.visibility).filter(Account.visibility != "full").all()
        non_full_ids = [r[0] for r in non_full_rows]
        stub_cnt = sum(1 for _, vis in non_full_rows if vis == "external_stub")

        if not non_full_ids:
            f_vis_tx = t_tx
        else:
            non_full_tx = int(
                db.query(func.count(Transaction.id))
                .filter(
                    or_(
                        Transaction.sender_account_id.in_(non_full_ids),
                        Transaction.receiver_account_id.in_(non_full_ids),
                    )
                )
                .scalar()
                or 0
            )
            f_vis_tx = max(0, t_tx - non_full_tx)

        susp_logins = int(
            db.query(func.count(LoginEvent.id)).filter(LoginEvent.is_suspicious.is_(True)).scalar() or 0
        )

        date_expr = func.date(Transaction.timestamp)
        trend_q = db.query(
            date_expr.label("d"),
            func.count(Transaction.id),
            func.coalesce(func.sum(case((Transaction.is_flagged.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(Transaction.amount), 0.0),
            func.coalesce(
                func.sum(case((Transaction.is_flagged.is_(True), Transaction.amount), else_=0.0)), 0.0
            ),
        )
        if max_ts is not None:
            trend_q = trend_q.filter(Transaction.timestamp >= _utc(max_ts) - timedelta(days=14))
        t_rows = trend_q.group_by(date_expr).order_by(date_expr.asc()).all()
        return t_tx, t_val, f_tx, s_tx, i_tx, t_accounts, stub_cnt, f_vis_tx, susp_logins, r_dist, t_rows

    (
        total_tx,
        total_value,
        flagged_tx_cnt,
        sim_tx_cnt,
        imp_tx_cnt,
        total_accounts,
        stub_accounts_cnt,
        full_vis_tx,
        suspicious_logins_cnt,
        risk_dist,
        trend_rows,
    ) = get_or_compute_tx_stats(f"dash_overview:{bind_url}", watermark, _compute_overview_aggs)
    trend_series = [
        {
            "date": str(r[0]),
            "total_count": int(r[1]),
            "flagged_count": int(r[2]),
            "total_amount": round(float(r[3]), 2),
            "flagged_amount": round(float(r[4]), 2),
        }
        for r in trend_rows
    ]

    clusters = db.query(MuleCluster).all()
    investigations = db.query(Investigation).order_by(Investigation.overall_risk_score.desc()).all()
    alerts = db.query(FraudAlert).order_by(FraudAlert.detected_at.desc()).limit(15).all()

    under_inv_accounts = {
        inv.primary_account_id for inv in investigations if inv.status in ("New", "Under Review", "Escalated")
    }
    active_investigations = [
        inv for inv in investigations if inv.status in ("New", "Under Review", "Escalated")
    ]
    cross_module_invs = [inv for inv in investigations if len(json.loads(inv.modules_involved_json)) >= 2]

    inv_by_account: dict[str, str] = {}
    for inv in investigations:
        if inv.primary_account_id not in inv_by_account:
            inv_by_account[inv.primary_account_id] = inv.id
        for rel_id in json.loads(inv.related_account_ids_json):
            if rel_id not in inv_by_account:
                inv_by_account[rel_id] = inv.id

    recent_alerts_out = [
        {
            "id": a.id,
            "module": a.module,
            "account_id": a.account_id,
            "title": a.title,
            "severity": a.severity,
            "risk_score": a.risk_score,
            "confidence": a.confidence,
            "status": a.status,
            "detected_at": _utc(a.detected_at).isoformat(),
            "investigation_id": inv_by_account.get(a.account_id),
        }
        for a in alerts
    ]

    return {
        "data_source_note": f"Mixed telemetry: {sim_tx_cnt} simulated + {imp_tx_cnt} imported transactions across {total_accounts} accounts.",
        "data_coverage": {
            "full_visibility_tx_count": full_vis_tx,
            "total_transactions": total_tx,
            "full_visibility_tx_pct": round((full_vis_tx / total_tx) * 100.0, 1) if total_tx > 0 else 100.0,
            "external_stub_accounts": stub_accounts_cnt,
            "simulated_tx_count": sim_tx_cnt,
            "imported_tx_count": imp_tx_cnt,
            "note": "Full visibility means both sender and receiver profiles are observed in this institution; external stubs have limited cross-bank visibility.",
        },
        "metrics": {
            "total_transactions": total_tx,
            "total_transaction_value": total_value,
            "suspicious_transactions": flagged_tx_cnt,
            "accounts_under_investigation": len(under_inv_accounts),
            "total_accounts": total_accounts,
            "suspicious_network_clusters": len(clusters),
            "account_takeover_alerts": suspicious_logins_cnt,
            "active_investigations": len(active_investigations),
            "cross_module_incidents": len(cross_module_invs),
        },
        "risk_distribution": [{"level": k, "count": v} for k, v in risk_dist.items()],
        "activity_trend": trend_series,
        "network_summary": [
            {
                "id": c.id,
                "cluster_name": c.cluster_name,
                "network_risk_score": c.network_risk_score,
                "risk_level": c.risk_level,
                "account_count": len(json.loads(c.account_ids_json)),
                "patterns": json.loads(c.detected_patterns_json),
                "coverage": json.loads(c.centrality_metrics_json).get("_cluster_coverage", 1.0),
            }
            for c in clusters
        ],
        "cross_module_summary": [
            {
                "id": inv.id,
                "incident_title": inv.incident_title,
                "primary_account_id": inv.primary_account_id,
                "modules_involved": json.loads(inv.modules_involved_json),
                "overall_risk_score": inv.overall_risk_score,
                "risk_level": inv.risk_level,
                "correlation_score": inv.correlation_score,
                "status": inv.status,
            }
            for inv in cross_module_invs[:6]
        ],
        "recent_alerts": recent_alerts_out,
    }


@router.get("/analytics/summary")
def analytics_summary(
    module: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)

    tx_q = db.query(Transaction).filter(Transaction.timestamp >= cutoff)
    login_q = db.query(LoginEvent).filter(LoginEvent.timestamp >= cutoff)
    alert_q = db.query(FraudAlert).filter(FraudAlert.detected_at >= cutoff)
    if risk_level:
        tx_q = tx_q.filter(Transaction.risk_level == risk_level)
        login_q = login_q.filter(LoginEvent.risk_level == risk_level)
        alert_q = alert_q.filter(FraudAlert.severity == risk_level)
    if module:
        alert_q = alert_q.filter(FraudAlert.module == module)

    total_tx = int(tx_q.count())
    flagged_tx = int(tx_q.filter(Transaction.is_flagged.is_(True)).count())
    ato_cnt = int(login_q.filter(LoginEvent.is_suspicious.is_(True)).count())
    alerts = alert_q.all()
    clusters_cnt = int(db.query(func.count(MuleCluster.id)).scalar() or 0)

    investigations = db.query(Investigation).all()
    if risk_level:
        investigations = [i for i in investigations if i.risk_level == risk_level]
    if module:
        investigations = [i for i in investigations if module in json.loads(i.modules_involved_json)]

    status_counts: dict[str, int] = defaultdict(int)
    for inv in investigations:
        status_counts[inv.status] += 1
    total_inv = len(investigations)
    fp_count = status_counts.get("False Positive", 0)
    resolved_count = status_counts.get("Resolved", 0)

    alert_trends: dict[str, dict[str, int]] = defaultdict(
        lambda: {"upi_fraud": 0, "money_mule": 0, "account_takeover": 0, "cross_module": 0}
    )
    for a in alerts:
        dkey = _utc(a.detected_at).strftime("%Y-%m-%d")
        if a.module in alert_trends[dkey]:
            alert_trends[dkey][a.module] += 1

    risk_dist = {"Low": 0, "Medium": 0, "High": 0, "Critical": 0}
    for lvl, cnt in (
        tx_q.with_entities(Transaction.risk_level, func.count(Transaction.id))
        .group_by(Transaction.risk_level)
        .all()
    ):
        if lvl in risk_dist:
            risk_dist[lvl] = int(cnt)

    model_eval = evaluate_upi_detector(build_labeled_evaluation_dataset())
    held_out_eval = run_heldout_db_evaluation(db)

    return {
        "filters": {"module": module, "risk_level": risk_level, "days": days},
        "kpis": {
            "total_transactions_analyzed": total_tx,
            "flagged_transactions": flagged_tx,
            "total_alerts": len(alerts),
            "suspicious_clusters": clusters_cnt,
            "ato_alerts": ato_cnt,
            "cross_module_incidents": sum(
                1 for i in investigations if len(json.loads(i.modules_involved_json)) >= 2
            ),
            "total_investigations": total_inv,
            "resolved_investigations": resolved_count,
            "false_positives": fp_count,
            "false_positive_rate_pct": round((fp_count / total_inv) * 100.0, 2) if total_inv > 0 else 0.0,
        },
        "risk_distribution": [{"level": k, "count": v} for k, v in risk_dist.items()],
        "investigation_statuses": [{"status": k, "count": v} for k, v in status_counts.items()],
        "alert_trends": [{"date": k, **v} for k, v in sorted(alert_trends.items())],
        "model_evaluation": model_eval,
        "held_out_evaluation": held_out_eval,
    }


@router.get("/settings/constraints")
def get_system_constraints(
    current_user: User = Depends(require_permission("read")),
):
    return {
        **get_detection_config().model_dump(),
        "model_info": get_persisted_model_info(),
        "alembic": get_alembic_revision_status(),
    }


@router.get("/analytics/export-csv")
def export_csv(
    dataset: str = Query(default="transactions", pattern="^(transactions|alerts|investigations)$"),
    risk_level: Optional[str] = Query(default=None),
    flagged_only: bool = Query(default=False),
    module: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("read")),
):
    buf = io.StringIO()
    writer = csv.writer(buf)

    if dataset == "transactions":
        writer.writerow(
            [
                "id",
                "sender_account_id",
                "receiver_account_id",
                "amount",
                "currency",
                "timestamp",
                "tx_type",
                "channel",
                "status",
                "risk_score",
                "risk_level",
                "confidence",
                "is_flagged",
                "data_source",
                "is_simulated",
            ]
        )
        q = db.query(Transaction)
        if risk_level:
            q = q.filter(Transaction.risk_level == risk_level)
        if flagged_only:
            q = q.filter(Transaction.is_flagged.is_(True))
        for t in q.order_by(Transaction.timestamp.desc()).limit(50000).all():
            row = [
                t.id,
                t.sender_account_id,
                t.receiver_account_id,
                t.amount,
                t.currency,
                t.timestamp.isoformat(),
                t.tx_type,
                t.channel,
                t.status,
                t.risk_score,
                t.risk_level,
                t.confidence,
                t.is_flagged,
                getattr(t, "data_source", "simulated"),
                t.is_simulated,
            ]
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
    elif dataset == "alerts":
        writer.writerow(
            [
                "id",
                "module",
                "account_id",
                "title",
                "severity",
                "risk_score",
                "confidence",
                "status",
                "detected_at",
            ]
        )
        q = db.query(FraudAlert)
        if module:
            q = q.filter(FraudAlert.module == module)
        if risk_level:
            q = q.filter(FraudAlert.severity == risk_level)
        if status:
            q = q.filter(FraudAlert.status == status)
        for a in q.order_by(FraudAlert.detected_at.desc()).limit(50000).all():
            row = [
                a.id,
                a.module,
                a.account_id,
                a.title,
                a.severity,
                a.risk_score,
                a.confidence,
                a.status,
                a.detected_at.isoformat(),
            ]
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
    elif dataset == "investigations":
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
        q = db.query(Investigation)
        if risk_level:
            q = q.filter(Investigation.risk_level == risk_level)
        if status:
            q = q.filter(Investigation.status == status)
        for inv in q.order_by(Investigation.created_at.desc()).limit(50000).all():
            if module and module not in json.loads(inv.modules_involved_json):
                continue
            row = [
                inv.id,
                inv.incident_title,
                inv.primary_account_id,
                inv.modules_involved_json,
                inv.overall_risk_score,
                inv.risk_level,
                inv.correlation_score,
                inv.confidence,
                inv.status,
                inv.created_at.isoformat(),
            ]
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
    else:
        raise HTTPException(status_code=400, detail="Unsupported dataset")

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=finshield_{dataset}.csv"},
    )
