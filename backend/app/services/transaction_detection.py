import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.detection_config import get_detection_config
from app.ml.upi_model import (
    FEATURE_NAMES,
    MLScoreResult,
    UPIAnomalyModel,
    compute_rule_stat_score_split,
    evaluate_time_split_comparison,
)
from app.models.entities import Account, FraudAlert, Transaction
from app.utils.scoring import build_explanation, clamp_score, classify_risk


def _parse_active_hours(hours_str: str) -> tuple[int, int]:
    try:
        start_s, end_s = hours_str.split("-")
        return int(start_s), int(end_s)
    except (ValueError, TypeError, AttributeError):
        return 8, 22


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _index_transactions(
    all_txs: list[Transaction],
) -> tuple[dict[str, list[Transaction]], dict[str, list[Transaction]]]:
    by_sender: dict[str, list[Transaction]] = defaultdict(list)
    by_party: dict[str, list[Transaction]] = defaultdict(list)
    for t in all_txs:
        by_sender[t.sender_account_id].append(t)
        by_party[t.sender_account_id].append(t)
        if t.receiver_account_id != t.sender_account_id:
            by_party[t.receiver_account_id].append(t)
    return by_sender, by_party


def extract_transaction_features(
    tx: Transaction,
    sender: Account,
    receiver: Account,
    by_sender: dict[str, list[Transaction]],
    by_party: dict[str, list[Transaction]],
) -> tuple[dict[str, float], dict[str, Any]]:
    """
    Compute behavioral & statistical features for `tx` strictly using indexed events at or before `tx.timestamp`.
    """
    tx_time = _ensure_utc(tx.timestamp)
    prior_sender_txs = [
        t for t in by_sender.get(sender.id, []) if t.id != tx.id and _ensure_utc(t.timestamp) <= tx_time
    ]
    prior_receiver_txs = [
        t for t in by_party.get(receiver.id, []) if t.id != tx.id and _ensure_utc(t.timestamp) <= tx_time
    ]

    baseline_per_tx = max(
        sender.avg_monthly_tx_amount / max(sender.avg_tx_frequency, 1.0),
        1200.0,
    )
    if len(prior_sender_txs) >= 3:
        amounts = np.array([t.amount for t in prior_sender_txs], dtype=float)
        hist_mean = float(np.mean(amounts))
        hist_std = max(float(np.std(amounts)), hist_mean * 0.35, 400.0)
    else:
        hist_mean = baseline_per_tx
        hist_std = max(hist_mean * 0.45, 500.0)

    amount_ratio = float(tx.amount / max(hist_mean, 1.0))
    amount_zscore = float((tx.amount - hist_mean) / max(hist_std, 1.0))

    one_hour_ago = tx_time - timedelta(hours=1)
    one_day_ago = tx_time - timedelta(hours=24)

    tx_1h = sum(1 for t in prior_sender_txs if _ensure_utc(t.timestamp) >= one_hour_ago) + 1
    tx_24h = sum(1 for t in prior_sender_txs if _ensure_utc(t.timestamp) >= one_day_ago) + 1

    recent_24h_sum = (
        sum(t.amount for t in prior_sender_txs if _ensure_utc(t.timestamp) >= one_day_ago) + tx.amount
    )
    behavioral_shift_ratio = float(
        recent_24h_sum / max(hist_mean * max(sender.avg_tx_frequency / 30.0, 1.0), 500.0)
    )

    seen_receivers = {t.receiver_account_id for t in prior_sender_txs}
    is_new_beneficiary = 0.0 if receiver.id in seen_receivers else 1.0

    start_h, end_h = _parse_active_hours(sender.usual_active_hours)
    hr = tx_time.hour
    is_unusual_hour = 0.0 if (start_h <= hr <= end_h) else 1.0

    receiver_flagged_history = float(
        sum(1 for t in prior_receiver_txs if t.is_flagged or t.risk_score >= 55.0)
    )
    if receiver.risk_score >= 55.0 and receiver_flagged_history == 0:
        receiver_flagged_history = 1.0

    receiver_tx_count = float(len(prior_receiver_txs))

    features = {
        "amount_ratio": round(amount_ratio, 3),
        "amount_zscore": round(amount_zscore, 3),
        "tx_count_1h": float(tx_1h),
        "tx_count_24h": float(tx_24h),
        "is_new_beneficiary": is_new_beneficiary,
        "is_unusual_hour": is_unusual_hour,
        "receiver_flagged_history": receiver_flagged_history,
        "receiver_tx_count": receiver_tx_count,
        "behavioral_shift_ratio": round(behavioral_shift_ratio, 3),
    }
    meta = {
        "prior_sender_tx_count": len(prior_sender_txs),
        "hist_mean": round(hist_mean, 2),
        "hist_std": round(hist_std, 2),
        "usual_hours": sender.usual_active_hours,
        "tx_hour": hr,
        "recent_24h_sum": round(recent_24h_sum, 2),
    }
    return features, meta


def _extract_all_features(
    accounts_map: dict[str, Account],
    all_txs: list[Transaction],
) -> tuple[
    dict[
        str,
        tuple[dict[str, float], dict[str, Any], float, list[dict[str, Any]], dict[str, Any], dict[str, Any]],
    ],
    list[list[float]],
    list[list[float]],
]:
    by_sender, by_party = _index_transactions(all_txs)
    extracted: dict[
        str,
        tuple[dict[str, float], dict[str, Any], float, list[dict[str, Any]], dict[str, Any], dict[str, Any]],
    ] = {}
    rule_filtered_vectors: list[list[float]] = []
    all_vectors: list[list[float]] = []

    for tx in all_txs:
        sender = accounts_map.get(tx.sender_account_id)
        receiver = accounts_map.get(tx.receiver_account_id)
        if not sender or not receiver:
            continue
        feats, meta = extract_transaction_features(tx, sender, receiver, by_sender, by_party)
        rule_s, factors, s_sig, c_sig = compute_rule_stat_score_split(
            feats,
            sender_visibility=getattr(sender, "visibility", "full"),
            receiver_visibility=getattr(receiver, "visibility", "full"),
        )
        extracted[tx.id] = (feats, meta, rule_s, factors, s_sig, c_sig)
        vec = [feats[k] for k in FEATURE_NAMES]
        all_vectors.append(vec)
        if rule_s < 30.0:
            rule_filtered_vectors.append(vec)

    return extracted, rule_filtered_vectors, all_vectors


def retrain_upi_model(db: Session, training_mode: str = "rule_filtered") -> dict[str, Any]:
    """Explicitly train and persist the unsupervised IsolationForest model (never uses ground_truth_label)."""
    cfg = get_detection_config()
    accounts = {a.id: a for a in db.query(Account).all()}
    all_txs = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    _, rule_vecs, all_vecs = _extract_all_features(accounts, all_txs)

    if training_mode == "unsupervised" or len(rule_vecs) < cfg.upi.min_ml_samples:
        vectors = all_vecs
        effective_mode = "unsupervised"
    else:
        vectors = rule_vecs
        effective_mode = "rule_filtered"

    model = UPIAnomalyModel(contamination=cfg.upi.iforest_contamination, random_state=42)
    if len(vectors) >= cfg.upi.min_ml_samples:
        model.fit(np.array(vectors, dtype=float), training_mode=effective_mode)
        model.save()
    return model.metadata()


def _load_or_train_persisted_model(
    rule_vecs: list[list[float]],
    all_vecs: list[list[float]],
) -> UPIAnomalyModel:
    cfg = get_detection_config()
    persisted = UPIAnomalyModel.load()
    if persisted and persisted.is_trained:
        return persisted
    vectors = rule_vecs if len(rule_vecs) >= cfg.upi.min_ml_samples else all_vecs
    effective_mode = "rule_filtered" if len(rule_vecs) >= cfg.upi.min_ml_samples else "unsupervised"
    model = UPIAnomalyModel(contamination=cfg.upi.iforest_contamination, random_state=42)
    if len(vectors) >= cfg.upi.min_ml_samples:
        model.fit(np.array(vectors, dtype=float), training_mode=effective_mode)
        model.save()
    return model


def _apply_score(
    tx: Transaction,
    sender: Account,
    receiver: Account,
    features: dict[str, float],
    meta: dict[str, Any],
    rule_score: float,
    factors: list[dict[str, Any]],
    sender_signals: dict[str, Any],
    counterparty_signals: dict[str, Any],
    model: UPIAnomalyModel,
    precomputed_ml: MLScoreResult | None = None,
) -> dict[str, Any]:
    cfg = get_detection_config().upi
    if precomputed_ml is not None:
        ml_res = precomputed_ml
    else:
        vec = [features[k] for k in FEATURE_NAMES]
        ml_res = model.score_vector(vec)

    if ml_res.is_trained:
        combined_score = clamp_score(cfg.rule_weight * rule_score + cfg.ml_weight * ml_res.ml_anomaly_score)
    else:
        combined_score = clamp_score(rule_score)

    risk_level = classify_risk(combined_score)

    hist_depth = meta["prior_sender_tx_count"]
    depth_conf = min(0.45, 0.15 + 0.05 * min(hist_depth, 6))
    if ml_res.is_trained:
        agreement = 1.0 - abs(rule_score - ml_res.ml_anomaly_score) / 100.0
        model_conf = 0.25 + 0.25 * agreement
    else:
        model_conf = 0.20

    sender_vis = getattr(sender, "visibility", "full")
    receiver_vis = getattr(receiver, "visibility", "full")
    stub_penalty = 0.0
    if sender_vis == "external_stub":
        stub_penalty += 0.20
    if receiver_vis == "external_stub":
        stub_penalty += 0.18

    confidence = round(min(0.96, max(0.35, depth_conf + model_conf - stub_penalty)), 2)

    observed_facts = [
        f"Transaction {tx.id} transferred INR {tx.amount:,.2f} via {tx.channel} ({tx.tx_type}) from {sender.id} to {receiver.id}.",
        f"Sender {sender.id} visibility='{sender_vis}', {hist_depth} prior recorded tx(s), historical mean INR {meta['hist_mean']:,.2f}.",
        f"Sender 1-hour outgoing count: {int(features['tx_count_1h'])}; 24-hour outgoing count: {int(features['tx_count_24h'])}.",
        (
            f"Recipient {receiver.id} is an external institution stub ({receiver.bank_code or 'EXTERNAL'})."
            if receiver_vis == "external_stub"
            else f"Recipient {receiver.id} relationship status: {'New beneficiary' if features['is_new_beneficiary'] else 'Previously transacted'}; recipient prior tx count: {int(features['receiver_tx_count'])}."
        ),
    ]
    anomalies = [f"{f['factor']}: {f['value']}" for f in factors]
    if ml_res.is_trained and ml_res.ml_anomaly_score >= cfg.flagged_threshold:
        anomalies.append(
            f"IsolationForest multivariate anomaly score elevated ({ml_res.ml_anomaly_score:.1f}/100, decision={ml_res.raw_decision_function})."
        )

    inferences = []
    if combined_score >= get_detection_config().risk_tiers.critical_min:
        inferences.append(
            "Multiple independent statistical and behavioral indicators diverge sharply from the sender's baseline; warrants priority investigator review."
        )
    elif combined_score >= cfg.flagged_threshold:
        inferences.append(
            "Transaction exhibits significant behavioral deviation consistent with potential unauthorized or high-risk transfer activity."
        )
    elif combined_score >= get_detection_config().risk_tiers.medium_min:
        inferences.append(
            "Moderate anomaly signals detected; could reflect legitimate exceptional spending or early suspicious behavior."
        )
    else:
        inferences.append(
            "Transaction aligns closely with the sender's established historical activity profile."
        )

    uncertainty_notes = []
    if receiver_vis == "external_stub":
        uncertainty_notes.append("Counterparty is at another institution; network signals unavailable.")
    if sender_vis == "external_stub":
        uncertainty_notes.append("Sender is at another institution; historical baseline signals unavailable.")
    if hist_depth < 3 and sender_vis != "external_stub":
        uncertainty_notes.append(
            f"Limited sender history ({hist_depth} prior transactions): baseline relies partially on account profile defaults."
        )
    if not ml_res.is_trained:
        uncertainty_notes.append(
            "Unsupervised ML model skipped due to insufficient persisted training samples."
        )

    recommended_actions = []
    if combined_score >= cfg.flagged_threshold:
        recommended_actions.extend(
            [
                "Cross-check recent login and device telemetry for sender account.",
                "Inspect recipient account's incoming/outgoing network cluster for rapid fund forwarding.",
                "Verify transaction authorization with account holder via independently verified contact channel.",
            ]
        )
    elif combined_score >= get_detection_config().risk_tiers.medium_min:
        recommended_actions.append(
            "Monitor subsequent 24-hour transaction velocity and recipient interactions."
        )
    else:
        recommended_actions.append(
            "No immediate escalation required; retain in standard monitoring baseline."
        )

    summary = (
        f"Transaction {tx.id} classified as {risk_level} Risk ({combined_score:.1f}/100, confidence {confidence:.0%}). "
        + (
            f"Primary drivers: {', '.join(f['factor'] for f in factors[:3])}."
            if factors
            else "No significant anomaly rules triggered."
        )
    )

    explanation = build_explanation(
        summary=summary,
        observed_facts=observed_facts,
        anomalies_detected=anomalies,
        inferences=inferences,
        contributing_factors=factors,
        recommended_actions=recommended_actions,
        uncertainty_notes=uncertainty_notes,
    )
    explanation["features"] = features
    explanation["rule_score"] = rule_score
    explanation["ml_anomaly_score"] = ml_res.ml_anomaly_score
    explanation["model_version"] = model.version
    explanation["sender_signals"] = sender_signals
    explanation["counterparty_signals"] = counterparty_signals

    tx.risk_score = combined_score
    tx.risk_level = risk_level
    tx.confidence = confidence
    tx.ml_anomaly_score = ml_res.ml_anomaly_score
    tx.rule_score = rule_score
    tx.is_flagged = combined_score >= cfg.flagged_threshold
    if tx.is_flagged:
        tx.status = "flagged"
    elif tx.status == "flagged":
        tx.status = "completed"
    tx.explanation_json = json.dumps(explanation)

    return {
        "transaction_id": tx.id,
        "risk_score": combined_score,
        "risk_level": risk_level,
        "confidence": confidence,
        "rule_score": rule_score,
        "ml_anomaly_score": ml_res.ml_anomaly_score,
        "model_version": model.version,
        "is_flagged": tx.is_flagged,
        "explanation": explanation,
    }


def run_upi_detection_all(db: Session) -> dict[str, Any]:
    """Analyze all transactions in the database and sync UPI FraudAlerts."""
    accounts = {a.id: a for a in db.query(Account).all()}
    all_txs = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    if not all_txs:
        return {"analyzed": 0, "flagged": 0, "ml_model_trained": False}

    extracted, rule_vecs, all_vecs = _extract_all_features(accounts, all_txs)
    model = _load_or_train_persisted_model(rule_vecs, all_vecs)

    db.query(FraudAlert).filter(FraudAlert.module == "upi_fraud").delete(synchronize_session=False)

    tx_with_feats = [tx for tx in all_txs if tx.id in extracted]
    batch_vecs = [[extracted[tx.id][0][k] for k in FEATURE_NAMES] for tx in tx_with_feats]
    ml_results = model.score_batch(batch_vecs)

    flagged_count = 0
    for tx, ml_res in zip(tx_with_feats, ml_results):
        sender = accounts[tx.sender_account_id]
        receiver = accounts[tx.receiver_account_id]
        feats, meta, rule_s, factors, s_sig, c_sig = extracted[tx.id]
        res = _apply_score(
            tx, sender, receiver, feats, meta, rule_s, factors, s_sig, c_sig, model, precomputed_ml=ml_res
        )
        if res["is_flagged"]:
            flagged_count += 1
            db.add(
                FraudAlert(
                    id=f"ALT-UPI-{tx.id}",
                    module="upi_fraud",
                    account_id=tx.sender_account_id,
                    transaction_id=tx.id,
                    title=f"Suspicious UPI Transfer INR {tx.amount:,.0f} -> {tx.receiver_account_id}",
                    severity=res["risk_level"],
                    risk_score=res["risk_score"],
                    confidence=res["confidence"],
                    status="New",
                    explanation_json=tx.explanation_json,
                    detected_at=_ensure_utc(tx.timestamp),
                )
            )

    db.commit()
    return {
        "analyzed": len(all_txs),
        "flagged": flagged_count,
        "ml_model_trained": model.is_trained,
        "model_version": model.version,
    }


def analyze_single_transaction(db: Session, tx: Transaction) -> dict[str, Any]:
    """
    Score a newly ingested transaction using ONLY the persisted IsolationForest model (no retraining)
    and indexed queries scoped to sender & receiver history.
    """
    sender = db.query(Account).filter(Account.id == tx.sender_account_id).first()
    receiver = db.query(Account).filter(Account.id == tx.receiver_account_id).first()
    relevant_txs = (
        db.query(Transaction)
        .filter(
            or_(
                Transaction.sender_account_id == tx.sender_account_id,
                Transaction.sender_account_id == tx.receiver_account_id,
                Transaction.receiver_account_id == tx.receiver_account_id,
            )
        )
        .order_by(Transaction.timestamp.asc())
        .all()
    )
    by_sender, by_party = _index_transactions(relevant_txs)
    feats, meta = extract_transaction_features(tx, sender, receiver, by_sender, by_party)
    rule_s, factors, s_sig, c_sig = compute_rule_stat_score_split(
        feats,
        sender_visibility=getattr(sender, "visibility", "full"),
        receiver_visibility=getattr(receiver, "visibility", "full"),
    )

    model = UPIAnomalyModel.load() or UPIAnomalyModel()
    res = _apply_score(tx, sender, receiver, feats, meta, rule_s, factors, s_sig, c_sig, model)

    if res["is_flagged"]:
        existing = db.query(FraudAlert).filter(FraudAlert.id == f"ALT-UPI-{tx.id}").first()
        if not existing:
            db.add(
                FraudAlert(
                    id=f"ALT-UPI-{tx.id}",
                    module="upi_fraud",
                    account_id=tx.sender_account_id,
                    transaction_id=tx.id,
                    title=f"Suspicious UPI Transfer INR {tx.amount:,.0f} -> {tx.receiver_account_id}",
                    severity=res["risk_level"],
                    risk_score=res["risk_score"],
                    confidence=res["confidence"],
                    status="New",
                    explanation_json=tx.explanation_json,
                    detected_at=_ensure_utc(tx.timestamp),
                )
            )
    db.commit()
    return res


def run_heldout_db_evaluation(db: Session) -> dict[str, Any]:
    """Evaluate detector over chronologically split DB transactions that carry ground_truth_label."""
    accounts = {a.id: a for a in db.query(Account).all()}
    labeled_txs = (
        db.query(Transaction)
        .filter(Transaction.ground_truth_label.isnot(None))
        .order_by(Transaction.timestamp.asc())
        .all()
    )
    if len(labeled_txs) < 50:
        return {"available": False, "reason": "Fewer than 50 labeled DB transactions."}

    all_txs = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    extracted, _, _ = _extract_all_features(accounts, all_txs)
    records = []
    for tx in labeled_txs:
        if tx.id not in extracted:
            continue
        feats = extracted[tx.id][0]
        label = 0 if tx.ground_truth_label == "normal" else 1
        records.append({"label": label, "features": feats})

    return evaluate_time_split_comparison(records)
