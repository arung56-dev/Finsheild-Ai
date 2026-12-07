import json
import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.detection_config import get_detection_config
from app.models.entities import Account, Device, FraudAlert, LoginEvent, Transaction
from app.utils.scoring import build_explanation, clamp_score, classify_risk


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _parse_active_hours(hours_str: str) -> tuple[int, int]:
    try:
        s, e = hours_str.split("-")
        return int(s), int(e)
    except (ValueError, TypeError, AttributeError):
        return 8, 22


def score_login_event(
    ev: LoginEvent,
    account: Account,
    known_devices: list[Device],
    account_logins: list[LoginEvent],
    account_txs: list[Transaction],
) -> dict[str, Any]:
    """Evaluate a login event against account history, device registry, travel feasibility, and post-login txns."""
    cfg = get_detection_config().ato
    ev_time = _utc(ev.timestamp)
    prior_logins = [l for l in account_logins if l.id != ev.id and _utc(l.timestamp) <= ev_time]
    prior_logins.sort(key=lambda l: _utc(l.timestamp))

    trusted_fps = {d.device_fingerprint for d in known_devices if d.is_trusted}
    seen_fps_prior = {l.device_fingerprint for l in prior_logins if l.login_status == "success"}
    is_new_device = ev.device_fingerprint not in trusted_fps and ev.device_fingerprint not in seen_fps_prior

    # Failed login burst in configured window
    recent_failed = [
        l
        for l in prior_logins
        if l.login_status == "failed"
        and 0 <= (ev_time - _utc(l.timestamp)).total_seconds() <= cfg.failed_window_seconds
    ]

    # Distinct devices seen in configured multi-device window
    recent_devices = {
        l.device_fingerprint
        for l in prior_logins
        if 0 <= (ev_time - _utc(l.timestamp)).total_seconds() <= cfg.multi_device_window_seconds
    }
    recent_devices.add(ev.device_fingerprint)

    # Location & impossible travel vs most recent prior successful login or home location
    last_success = next((l for l in reversed(prior_logins) if l.login_status == "success"), None)
    if last_success:
        dist_km = _haversine_km(last_success.latitude, last_success.longitude, ev.latitude, ev.longitude)
        elapsed_h = max((ev_time - _utc(last_success.timestamp)).total_seconds() / 3600.0, 0.05)
        speed_kmh = dist_km / elapsed_h
        ref_loc = last_success.approx_location
    else:
        dist_km = _haversine_km(account.home_lat, account.home_lon, ev.latitude, ev.longitude)
        elapsed_h = 24.0
        speed_kmh = dist_km / elapsed_h
        ref_loc = account.home_location

    home_dist_km = _haversine_km(account.home_lat, account.home_lon, ev.latitude, ev.longitude)
    start_h, end_h = _parse_active_hours(account.usual_active_hours)
    unusual_hour = not (start_h <= ev_time.hour <= end_h)

    # Post-login high-value / suspicious transaction within configured window
    post_login_txs = [
        t
        for t in account_txs
        if 0 <= (_utc(t.timestamp) - ev_time).total_seconds() <= cfg.post_login_tx_window_seconds
    ]
    baseline_tx = max(account.avg_monthly_tx_amount / max(account.avg_tx_frequency, 1.0), 1200.0)
    post_suspicious_txs = [
        t
        for t in post_login_txs
        if t.is_flagged or t.risk_score >= cfg.suspicious_threshold or t.amount >= 3.0 * baseline_tx
    ]

    score = 0.0
    factors: list[dict[str, Any]] = []

    if is_new_device:
        pts = 26.0
        score += pts
        factors.append(
            {
                "factor": "Unrecognized Device Fingerprint",
                "value": f"{ev.device_name} ({ev.browser}) not in trusted history",
                "weight": pts,
            }
        )

    if (
        last_success
        and dist_km >= cfg.improbable_travel_min_km
        and speed_kmh >= cfg.improbable_travel_min_speed_kmh
    ):
        pts = 28.0
        score += pts
        factors.append(
            {
                "factor": "Improbable Travel Velocity",
                "value": f"~{dist_km:,.0f} km from {ref_loc} in {elapsed_h:.1f}h (~{speed_kmh:,.0f} km/h)",
                "weight": pts,
            }
        )
    elif home_dist_km >= cfg.unusual_home_distance_km:
        pts = 16.0
        score += pts
        factors.append(
            {
                "factor": "Unusual Approximate Login Location",
                "value": f"{ev.approx_location} (~{home_dist_km:,.0f} km from home {account.home_location})",
                "weight": pts,
            }
        )

    if len(recent_failed) >= cfg.failed_burst_count:
        pts = min(26.0, 16.0 + 3.0 * len(recent_failed))
        score += pts
        factors.append(
            {
                "factor": "Repeated Failed Login Attempts",
                "value": f"{len(recent_failed)} failed attempt(s) in prior 60 min",
                "weight": pts,
            }
        )
    elif ev.login_status == "failed" and len(recent_failed) >= 1:
        pts = 10.0
        score += pts
        factors.append(
            {
                "factor": "Consecutive Failed Login Attempt",
                "value": f"{len(recent_failed) + 1} failed attempts within 60 min",
                "weight": pts,
            }
        )

    if len(recent_devices) >= 2 and is_new_device:
        pts = 12.0
        score += pts
        factors.append(
            {
                "factor": "Multi-Device Access Switch",
                "value": f"{len(recent_devices)} distinct devices observed within 2h",
                "weight": pts,
            }
        )

    if unusual_hour:
        pts = 10.0
        score += pts
        factors.append(
            {
                "factor": "Unusual Login Time",
                "value": f"{ev_time.strftime('%H:%M UTC')} outside usual {account.usual_active_hours} window",
                "weight": pts,
            }
        )

    if ev.login_status == "success" and post_suspicious_txs:
        pts = 22.0
        score += pts
        factors.append(
            {
                "factor": "Post-Login High-Risk Transaction",
                "value": f"{len(post_suspicious_txs)} elevated transfer(s) within 2h of login",
                "weight": pts,
            }
        )

    final_score = clamp_score(score)
    risk_level = classify_risk(final_score)

    # Confidence based on prior login baseline depth & telemetry availability
    history_depth = len(prior_logins)
    confidence = round(
        min(0.94, max(0.50, 0.52 + 0.05 * min(history_depth, 7) + (0.07 if post_suspicious_txs else 0.0))), 2
    )

    observed_facts = [
        f"Login event {ev.id} ({ev.login_status}) on account {account.id} via {ev.auth_method} at {ev_time.isoformat()}.",
        f"Device: {ev.device_name} | Browser: {ev.browser} | Network ID: {ev.ip_address}.",
        f"Approximate location from simulated telemetry: {ev.approx_location} (account baseline: {account.home_location}).",
        f"Account has {len(known_devices)} registered device(s) and {history_depth} prior login event(s).",
    ]
    anomalies = [f"{f['factor']}: {f['value']}" for f in factors]
    inferences = []
    if final_score >= 70.0:
        inferences.append(
            "Convergence of device novelty, access anomalies, and/or post-login transfer behavior indicates elevated account takeover likelihood."
        )
    elif final_score >= 50.0:
        inferences.append(
            "Access pattern deviates materially from the account's normal device/location baseline; verify legitimacy with holder."
        )
    else:
        inferences.append("Login characteristics remain consistent with established account access behavior.")

    uncertainty_notes = [
        "Approximate location derives from simulated network telemetry and cannot alone prove physical user location (VPNs/mobile roaming can trigger distance variance)."
    ]
    if history_depth < 3:
        uncertainty_notes.append(
            f"Limited login history ({history_depth} prior events) reduces baseline certainty."
        )

    recommended_actions = []
    if final_score >= cfg.suspicious_threshold:
        recommended_actions.extend(
            [
                "Request step-up identity verification and enforce multi-factor authentication.",
                "Review active sessions and revoke unrecognized device tokens.",
                "Contact the account holder via an independently verified channel before clearing flagged transactions.",
                "Escalate to unified cross-module investigation if linked to outbound UPI transfers.",
            ]
        )
    else:
        recommended_actions.append("Retain session under passive behavioral monitoring.")

    summary = f"Login {ev.id} on {account.id} assessed at {risk_level} takeover risk ({final_score:.1f}/100, confidence {confidence:.0%})."
    explanation = build_explanation(
        summary=summary,
        observed_facts=observed_facts,
        anomalies_detected=anomalies,
        inferences=inferences,
        contributing_factors=factors,
        recommended_actions=recommended_actions,
        uncertainty_notes=uncertainty_notes,
    )
    explanation["metrics"] = {
        "is_new_device": is_new_device,
        "recent_failed_attempts": len(recent_failed),
        "distance_from_last_km": round(dist_km, 1),
        "implied_speed_kmh": round(speed_kmh, 1),
        "post_login_suspicious_tx_ids": [t.id for t in post_suspicious_txs],
    }

    ev.risk_score = final_score
    ev.risk_level = risk_level
    ev.confidence = confidence
    ev.is_suspicious = final_score >= cfg.suspicious_threshold
    ev.explanation_json = json.dumps(explanation)

    return {
        "login_event_id": ev.id,
        "account_id": account.id,
        "risk_score": final_score,
        "risk_level": risk_level,
        "confidence": confidence,
        "is_suspicious": ev.is_suspicious,
        "explanation": explanation,
    }


def run_ato_detection_all(db: Session) -> dict[str, Any]:
    """Evaluate all LoginEvents in the database and sync Account Takeover FraudAlerts."""
    accounts = {a.id: a for a in db.query(Account).all()}
    all_devices = db.query(Device).all()
    all_logins = db.query(LoginEvent).order_by(LoginEvent.timestamp.asc()).all()
    all_txs = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()

    devices_by_acc: dict[str, list[Device]] = {}
    for d in all_devices:
        devices_by_acc.setdefault(d.account_id, []).append(d)

    logins_by_acc: dict[str, list[LoginEvent]] = {}
    for l in all_logins:
        logins_by_acc.setdefault(l.account_id, []).append(l)

    txs_by_acc: dict[str, list[Transaction]] = {}
    for t in all_txs:
        txs_by_acc.setdefault(t.sender_account_id, []).append(t)

    db.query(FraudAlert).filter(FraudAlert.module == "account_takeover").delete(synchronize_session=False)

    suspicious_count = 0
    for ev in all_logins:
        acc = accounts.get(ev.account_id)
        if not acc:
            continue
        res = score_login_event(
            ev,
            acc,
            devices_by_acc.get(acc.id, []),
            logins_by_acc.get(acc.id, []),
            txs_by_acc.get(acc.id, []),
        )
        if res["is_suspicious"]:
            suspicious_count += 1
            db.add(
                FraudAlert(
                    id=f"ALT-ATO-{ev.id}",
                    module="account_takeover",
                    account_id=ev.account_id,
                    login_event_id=ev.id,
                    title=f"Suspicious Login ({ev.approx_location} / {ev.device_name})",
                    severity=res["risk_level"],
                    risk_score=res["risk_score"],
                    confidence=res["confidence"],
                    status="New",
                    explanation_json=ev.explanation_json,
                    detected_at=_utc(ev.timestamp),
                )
            )
        if res["risk_score"] > acc.risk_score:
            acc.risk_score = res["risk_score"]
            acc.risk_level = classify_risk(acc.risk_score)

    db.commit()
    return {"analyzed": len(all_logins), "suspicious": suspicious_count}


def analyze_single_login_event(db: Session, ev: LoginEvent) -> dict[str, Any]:
    acc = db.query(Account).filter(Account.id == ev.account_id).first()
    devices = db.query(Device).filter(Device.account_id == ev.account_id).all()
    logins = (
        db.query(LoginEvent)
        .filter(LoginEvent.account_id == ev.account_id)
        .order_by(LoginEvent.timestamp.asc())
        .all()
    )
    txs = (
        db.query(Transaction)
        .filter(Transaction.sender_account_id == ev.account_id)
        .order_by(Transaction.timestamp.asc())
        .all()
    )

    res = score_login_event(ev, acc, devices, logins, txs)
    if res["is_suspicious"]:
        existing = db.query(FraudAlert).filter(FraudAlert.id == f"ALT-ATO-{ev.id}").first()
        if not existing:
            db.add(
                FraudAlert(
                    id=f"ALT-ATO-{ev.id}",
                    module="account_takeover",
                    account_id=ev.account_id,
                    login_event_id=ev.id,
                    title=f"Suspicious Login ({ev.approx_location} / {ev.device_name})",
                    severity=res["risk_level"],
                    risk_score=res["risk_score"],
                    confidence=res["confidence"],
                    status="New",
                    explanation_json=ev.explanation_json,
                    detected_at=_utc(ev.timestamp),
                )
            )
    db.commit()
    return res


def get_account_security_timeline(db: Session, account_id: str) -> dict[str, Any]:
    """Chronological security timeline combining devices, login events, and outgoing transactions."""
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        return {"account_id": account_id, "events": [], "devices": []}

    devices = db.query(Device).filter(Device.account_id == account_id).all()
    logins = db.query(LoginEvent).filter(LoginEvent.account_id == account_id).all()
    txs = db.query(Transaction).filter(Transaction.sender_account_id == account_id).all()

    trusted_fps = {d.device_fingerprint for d in devices if d.is_trusted}
    timeline: list[dict[str, Any]] = []

    for l in logins:
        is_new = l.device_fingerprint not in trusted_fps
        event_kind = (
            "failed_login"
            if l.login_status == "failed"
            else ("new_device_login" if is_new else "normal_login")
        )
        timeline.append(
            {
                "timestamp": _utc(l.timestamp).isoformat(),
                "category": "login",
                "event_kind": event_kind,
                "reference_id": l.id,
                "title": f"{l.login_status.upper()} login via {l.auth_method} ({l.device_name})",
                "detail": f"Location: {l.approx_location} | Network: {l.ip_address} | Browser: {l.browser}",
                "risk_score": l.risk_score,
                "risk_level": l.risk_level,
                "is_suspicious": l.is_suspicious,
            }
        )

    for t in txs:
        if t.is_flagged or t.risk_score >= 30.0:
            timeline.append(
                {
                    "timestamp": _utc(t.timestamp).isoformat(),
                    "category": "transaction",
                    "event_kind": "suspicious_transaction" if t.is_flagged else "elevated_transaction",
                    "reference_id": t.id,
                    "title": f"UPI {t.tx_type} INR {t.amount:,.2f} -> {t.receiver_account_id}",
                    "detail": f"Location: {t.location} | Channel: {t.channel} | Status: {t.status}",
                    "risk_score": t.risk_score,
                    "risk_level": t.risk_level,
                    "is_suspicious": t.is_flagged,
                }
            )

    timeline.sort(key=lambda item: item["timestamp"])
    return {
        "account_id": account_id,
        "account_holder": acc.holder_name,
        "home_location": acc.home_location,
        "devices": [
            {
                "id": d.id,
                "device_fingerprint": d.device_fingerprint,
                "device_name": d.device_name,
                "os": d.os,
                "browser": d.browser,
                "is_trusted": d.is_trusted,
                "first_seen": _utc(d.first_seen).isoformat(),
                "last_seen": _utc(d.last_seen).isoformat(),
            }
            for d in devices
        ],
        "events": timeline,
    }
