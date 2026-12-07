import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.detection_config import get_detection_config
from app.models.entities import (
    Account,
    FraudAlert,
    Investigation,
    InvestigationEvidence,
    LoginEvent,
    MuleCluster,
    Transaction,
)
from app.utils.scoring import build_explanation, clamp_score, classify_risk


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def run_cross_module_correlation(db: Session, preserve_existing_notes: bool = True) -> dict[str, Any]:
    """
    Correlate findings across UPI Fraud, Money Mule Network, and Account Takeover modules.

    Methodology:
    - Links signals ONLY via verified causal/temporal or fund-flow relationships (never combines unrelated accounts).
    - Scores unified incidents using signal severity, evidence reliability, cross-module synergy,
      and false-positive counter-indicators rather than naively averaging scores.
    """
    corr_cfg = get_detection_config().correlation
    accounts = {a.id: a for a in db.query(Account).all()}
    flagged_txs = (
        db.query(Transaction)
        .filter(Transaction.is_flagged.is_(True))
        .order_by(Transaction.timestamp.asc())
        .all()
    )
    all_txs = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    suspicious_logins = (
        db.query(LoginEvent)
        .filter(LoginEvent.is_suspicious.is_(True))
        .order_by(LoginEvent.timestamp.asc())
        .all()
    )
    clusters = db.query(MuleCluster).all()

    cluster_by_account: dict[str, MuleCluster] = {}
    cluster_accounts_map: dict[str, list[str]] = {}
    for clu in clusters:
        acc_ids = json.loads(clu.account_ids_json)
        cluster_accounts_map[clu.id] = acc_ids
        for aid in acc_ids:
            cluster_by_account[aid] = clu

    # Preserve existing statuses/notes keyed by both exact ID and (primary_account_id, modules_key)
    existing_state: dict[str, dict[str, Any]] = {}
    existing_by_acc_mods: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    protected_inv_ids: set[str] = set()
    if preserve_existing_notes:
        for inv in db.query(Investigation).all():
            state = {
                "id": inv.id,
                "status": inv.status,
                "decision_summary": inv.decision_summary,
                "has_notes": len(inv.notes) > 0,
            }
            existing_state[inv.id] = state
            mods_key = (inv.primary_account_id, tuple(sorted(json.loads(inv.modules_involved_json))))
            if mods_key not in existing_by_acc_mods or state["has_notes"] or inv.status != "New":
                existing_by_acc_mods[mods_key] = state
            if state["has_notes"] or inv.status != "New":
                protected_inv_ids.add(inv.id)

    # Rebuild cross_module alerts & auto-generated investigations cleanly
    db.query(FraudAlert).filter(FraudAlert.module == "cross_module").delete(synchronize_session=False)
    if not preserve_existing_notes:
        db.query(InvestigationEvidence).delete(synchronize_session=False)
        db.query(Investigation).delete(synchronize_session=False)
    else:
        # Remove only evidence so we can refresh evidences without wiping user notes/status if ID matches
        db.query(InvestigationEvidence).delete(synchronize_session=False)
    db.flush()

    used_tx_ids: set[str] = set()
    used_login_ids: set[str] = set()
    used_cluster_ids: set[str] = set()

    generated_investigations: list[dict[str, Any]] = []
    per_account_counter: dict[str, int] = {}

    # 1. Seed incidents from suspicious logins that connect to transactions and/or mule clusters,
    #    or from flagged transactions that connect to mule clusters.
    # 1. Group suspicious logins by account + 6-hour episode window so multiple failed/success
    #    attempts in the same attack burst stay unified in one ATO episode.
    logins_by_account: dict[str, list[LoginEvent]] = {}
    for l in suspicious_logins:
        logins_by_account.setdefault(l.account_id, []).append(l)

    login_episodes: list[list[LoginEvent]] = []
    for acc_id, acc_logins in logins_by_account.items():
        acc_logins.sort(key=lambda x: _utc(x.timestamp))
        ep: list[LoginEvent] = []
        for l in acc_logins:
            if (
                not ep
                or (_utc(l.timestamp) - _utc(ep[-1].timestamp)).total_seconds()
                <= corr_cfg.login_episode_gap_hours * 3600
            ):
                ep.append(l)
            else:
                login_episodes.append(ep)
                ep = [l]
        if ep:
            login_episodes.append(ep)

    candidate_seeds: list[dict[str, Any]] = []

    for ep_logins in login_episodes:
        acc_id = ep_logins[0].account_id
        ep_start = _utc(ep_logins[0].timestamp)
        ep_end = _utc(ep_logins[-1].timestamp)

        # Find flagged or elevated transactions from same account within [ep_start, ep_end + ato_to_upi_window]
        linked_txs = [
            tx
            for tx in all_txs
            if tx.sender_account_id == acc_id
            and tx.id not in used_tx_ids
            and 0 <= (_utc(tx.timestamp) - ep_start).total_seconds()
            and (_utc(tx.timestamp) - ep_end).total_seconds() <= corr_cfg.ato_to_upi_window_hours * 3600
            and (tx.is_flagged or tx.risk_score >= 45.0)
        ]

        # Check if primary account or any recipient of linked_txs is in a MuleCluster
        linked_clusters: list[MuleCluster] = []
        if acc_id in cluster_by_account:
            linked_clusters.append(cluster_by_account[acc_id])
        for tx in linked_txs:
            if tx.receiver_account_id in cluster_by_account:
                clu = cluster_by_account[tx.receiver_account_id]
                if clu not in linked_clusters:
                    linked_clusters.append(clu)

        # Also pull any downstream hop transactions inside those clusters within downstream window
        downstream_txs: list[Transaction] = []
        if linked_clusters:
            cluster_acc_set = {aid for clu in linked_clusters for aid in cluster_accounts_map[clu.id]}
            for tx in all_txs:
                if (
                    tx.sender_account_id in cluster_acc_set
                    and tx.receiver_account_id in cluster_acc_set
                    and 0
                    <= (_utc(tx.timestamp) - ep_start).total_seconds()
                    <= corr_cfg.downstream_cluster_window_hours * 3600
                ):
                    downstream_txs.append(tx)

        for l in ep_logins:
            used_login_ids.add(l.id)
        for t in linked_txs + downstream_txs:
            used_tx_ids.add(t.id)
        for c in linked_clusters:
            used_cluster_ids.add(c.id)

        candidate_seeds.append(
            {
                "primary_account_id": acc_id,
                "logins": ep_logins,
                "txs": linked_txs,
                "downstream_txs": downstream_txs,
                "clusters": linked_clusters,
            }
        )

    # 2. Group remaining flagged transactions by sender account (within 24h) + connected mule clusters
    remaining_flagged = [tx for tx in flagged_txs if tx.id not in used_tx_ids]
    grouped_by_sender: dict[str, list[Transaction]] = {}
    for tx in remaining_flagged:
        grouped_by_sender.setdefault(tx.sender_account_id, []).append(tx)

    for sender_id, txs in grouped_by_sender.items():
        # Split into 24-hour temporal windows so distant unrelated bursts stay independent
        windows: list[list[Transaction]] = []
        for tx in txs:
            if not windows:
                windows.append([tx])
            else:
                last_t = _utc(windows[-1][-1].timestamp)
                if (_utc(tx.timestamp) - last_t).total_seconds() <= corr_cfg.upi_burst_window_hours * 3600:
                    windows[-1].append(tx)
                else:
                    windows.append([tx])

        for win_txs in windows:
            linked_clusters = []
            if sender_id in cluster_by_account:
                linked_clusters.append(cluster_by_account[sender_id])
            for tx in win_txs:
                if tx.receiver_account_id in cluster_by_account:
                    clu = cluster_by_account[tx.receiver_account_id]
                    if clu not in linked_clusters:
                        linked_clusters.append(clu)
            for t in win_txs:
                used_tx_ids.add(t.id)
            for c in linked_clusters:
                used_cluster_ids.add(c.id)

            candidate_seeds.append(
                {
                    "primary_account_id": sender_id,
                    "logins": [],
                    "txs": win_txs,
                    "downstream_txs": [],
                    "clusters": linked_clusters,
                }
            )

    # 3. Remaining unlinked MuleClusters become standalone Money Mule investigations
    for clu in clusters:
        if clu.id in used_cluster_ids:
            continue
        acc_ids = cluster_accounts_map[clu.id]
        lead_acc = max(acc_ids, key=lambda aid: accounts[aid].risk_score if aid in accounts else 0.0)
        clu_txs = [
            tx for tx in all_txs if tx.sender_account_id in acc_ids and tx.receiver_account_id in acc_ids
        ][:8]
        candidate_seeds.append(
            {
                "primary_account_id": lead_acc,
                "logins": [],
                "txs": clu_txs,
                "downstream_txs": [],
                "clusters": [clu],
            }
        )

    # Score and persist each coherent incident
    seen_inv_ids: set[str] = set()
    for seed in candidate_seeds:
        primary_id = seed["primary_account_id"]
        if primary_id not in accounts:
            continue
        logins: list[LoginEvent] = seed["logins"]
        txs: list[Transaction] = seed["txs"]
        downstream_txs: list[Transaction] = seed["downstream_txs"]
        clus: list[MuleCluster] = seed["clusters"]

        modules_involved: list[str] = []
        if txs and any(t.is_flagged or t.risk_score >= 45.0 for t in txs):
            modules_involved.append("upi_fraud")
        if clus:
            modules_involved.append("money_mule")
        if logins:
            modules_involved.append("account_takeover")

        if not modules_involved:
            continue

        # Collect related accounts strictly from verified evidence edges
        related_accs: set[str] = {primary_id}
        for tx in txs + downstream_txs:
            related_accs.add(tx.sender_account_id)
            related_accs.add(tx.receiver_account_id)
        for clu in clus:
            related_accs.update(cluster_accounts_map.get(clu.id, []))

        # Evidence items with signal weight & reliability
        evidences_payload: list[dict[str, Any]] = []
        module_peak: dict[str, float] = {}

        if logins:
            top_login = max(logins, key=lambda l: l.risk_score)
            module_peak["account_takeover"] = top_login.risk_score
            for l in logins:
                evidences_payload.append(
                    {
                        "module": "account_takeover",
                        "evidence_type": "login_event",
                        "reference_id": l.id,
                        "description": f"Suspicious login on {l.account_id} from {l.device_name} at {l.approx_location} (score {l.risk_score:.1f})",
                        "severity": l.risk_level,
                        "signal_weight": 0.90,
                        "reliability_score": l.confidence or 0.78,
                        "data": {"score": l.risk_score, "timestamp": _utc(l.timestamp).isoformat()},
                    }
                )

        if txs and "upi_fraud" in modules_involved:
            top_tx = max(txs, key=lambda t: t.risk_score)
            module_peak["upi_fraud"] = top_tx.risk_score
            for t in txs:
                evidences_payload.append(
                    {
                        "module": "upi_fraud",
                        "evidence_type": "transaction",
                        "reference_id": t.id,
                        "description": f"UPI {t.tx_type} INR {t.amount:,.2f} from {t.sender_account_id} to {t.receiver_account_id} (score {t.risk_score:.1f})",
                        "severity": t.risk_level,
                        "signal_weight": 1.0,
                        "reliability_score": t.confidence or 0.88,
                        "data": {
                            "score": t.risk_score,
                            "amount": t.amount,
                            "timestamp": _utc(t.timestamp).isoformat(),
                        },
                    }
                )

        if clus:
            top_clu = max(clus, key=lambda c: c.network_risk_score)
            module_peak["money_mule"] = top_clu.network_risk_score
            for c in clus:
                evidences_payload.append(
                    {
                        "module": "money_mule",
                        "evidence_type": "network_cluster",
                        "reference_id": c.id,
                        "description": f"{c.cluster_name}: {c.pattern_summary} (network score {c.network_risk_score:.1f})",
                        "severity": c.risk_level,
                        "signal_weight": 0.95,
                        "reliability_score": 0.85,
                        "data": {
                            "score": c.network_risk_score,
                            "accounts": cluster_accounts_map.get(c.id, []),
                        },
                    }
                )

        # Correlation Rules Evaluation
        correlation_rules_triggered: list[dict[str, Any]] = []
        synergy_bonus = 0.0

        if "account_takeover" in modules_involved and "upi_fraud" in modules_involved:
            min_gap_min = min(
                (_utc(t.timestamp) - _utc(l.timestamp)).total_seconds() / 60.0
                for l in logins
                for t in txs
                if _utc(t.timestamp) >= _utc(l.timestamp)
            )
            synergy_bonus += 14.0
            correlation_rules_triggered.append(
                {
                    "rule_id": "CORR-01",
                    "name": "Suspicious Login Followed by Unusual UPI Transfer",
                    "detail": f"Anomalous login on {primary_id} preceded high-risk UPI transfer by {min_gap_min:.0f} min.",
                    "weight": 14.0,
                }
            )

        if "upi_fraud" in modules_involved and "money_mule" in modules_involved:
            synergy_bonus += 14.0
            correlation_rules_triggered.append(
                {
                    "rule_id": "CORR-02",
                    "name": "Flagged UPI Recipient Connected to Mule Network Cluster",
                    "detail": f"Funds from flagged transfer entered detected network cluster ({', '.join(c.id for c in clus)}).",
                    "weight": 14.0,
                }
            )

        if len(modules_involved) == 3:
            synergy_bonus += 10.0  # Total +38? Wait: cap synergy cleanly below
            correlation_rules_triggered.append(
                {
                    "rule_id": "CORR-03",
                    "name": "Tri-Module Cross-Channel Convergence (ATO -> UPI -> Mule Network)",
                    "detail": "Access compromise signal, anomalous fund origination, and multi-hop mule network align in one timeline.",
                    "weight": 10.0,
                }
            )

        # Weighted evidence score (not naive mean!)
        weighted_sum = sum(
            module_peak[m] * (1.0 if m == "upi_fraud" else 0.92 if m == "money_mule" else 0.88)
            for m in modules_involved
        )
        weight_total = sum(
            1.0 if m == "upi_fraud" else 0.92 if m == "money_mule" else 0.88 for m in modules_involved
        )
        base_evidence_score = weighted_sum / max(weight_total, 1.0)

        # False-positive dampening / Single-indicator guardrail
        fp_notes: list[str] = []
        fp_adjustment = 0.0
        if len(modules_involved) == 1:
            # Single indicator should not trivially inflate to Critical unless extreme
            if base_evidence_score < 85.0:
                fp_adjustment -= 4.0
            fp_notes.append("Single-module detection only; no cross-channel corroboration observed yet.")

        overall_risk = clamp_score(
            0.75 * base_evidence_score
            + 0.25 * max(module_peak.values())
            + min(corr_cfg.synergy_bonus_cap, synergy_bonus)
            + fp_adjustment
        )
        if len(modules_involved) == 1 and max(module_peak.values()) < corr_cfg.single_module_extreme_override:
            overall_risk = min(overall_risk, corr_cfg.single_module_risk_cap)

        risk_level = classify_risk(overall_risk)
        correlation_score = clamp_score((len(modules_involved) / 3.0) * 60.0 + min(40.0, synergy_bonus * 1.1))

        # Confidence combines evidence reliability & number of corroborating channels
        avg_rel = sum(e["reliability_score"] for e in evidences_payload) / max(len(evidences_payload), 1)
        confidence = round(min(0.97, max(0.50, avg_rel * (0.82 + 0.06 * len(modules_involved)))), 2)

        for cr in correlation_rules_triggered:
            evidences_payload.append(
                {
                    "module": "cross_module",
                    "evidence_type": "correlation_rule",
                    "reference_id": cr["rule_id"],
                    "description": f"{cr['name']}: {cr['detail']}",
                    "severity": risk_level,
                    "signal_weight": cr["weight"] / 15.0,
                    "reliability_score": confidence,
                    "data": cr,
                }
            )

        # Chronological unified timeline
        timeline: list[dict[str, Any]] = []
        for l in logins:
            timeline.append(
                {
                    "timestamp": _utc(l.timestamp).isoformat(),
                    "module": "account_takeover",
                    "event_type": "Suspicious Login",
                    "reference_id": l.id,
                    "account_id": l.account_id,
                    "summary": f"{l.login_status.upper()} login from {l.device_name} at {l.approx_location} (Risk {l.risk_score:.0f})",
                }
            )
        for t in txs:
            timeline.append(
                {
                    "timestamp": _utc(t.timestamp).isoformat(),
                    "module": "upi_fraud",
                    "event_type": "Flagged UPI Transfer" if t.is_flagged else "UPI Transfer",
                    "reference_id": t.id,
                    "account_id": t.sender_account_id,
                    "summary": f"INR {t.amount:,.2f} sent {t.sender_account_id} -> {t.receiver_account_id} (Risk {t.risk_score:.0f})",
                }
            )
        for t in downstream_txs:
            if t not in txs:
                timeline.append(
                    {
                        "timestamp": _utc(t.timestamp).isoformat(),
                        "module": "money_mule",
                        "event_type": "Rapid Mule Hop",
                        "reference_id": t.id,
                        "account_id": t.sender_account_id,
                        "summary": f"Downstream transfer INR {t.amount:,.2f}: {t.sender_account_id} -> {t.receiver_account_id}",
                    }
                )
        timeline.sort(key=lambda item: item["timestamp"])

        # Determine stable deterministic Investigation ID per primary account
        mods_key = (primary_id, tuple(sorted(modules_involved)))
        matched_state = existing_by_acc_mods.get(mods_key) if preserve_existing_notes else None
        if matched_state and matched_state["id"] not in seen_inv_ids:
            inv_id = matched_state["id"]
        else:
            seq = per_account_counter.get(primary_id, 1)
            inv_id = f"INV-{primary_id}-{seq:03d}"
            while inv_id in seen_inv_ids:
                seq += 1
                inv_id = f"INV-{primary_id}-{seq:03d}"
            per_account_counter[primary_id] = seq + 1
        seen_inv_ids.add(inv_id)

        if len(modules_involved) >= 2:
            title = f"Cross-Module Incident on {primary_id}: {' + '.join(m.replace('_', ' ').title() for m in modules_involved)}"
        else:
            mod_label = modules_involved[0].replace("_", " ").title()
            title = f"{mod_label} Investigation: {primary_id}"

        observed_facts = [
            e["description"] for e in evidences_payload if e["evidence_type"] != "correlation_rule"
        ]
        anomalies = [f"{cr['name']}: {cr['detail']}" for cr in correlation_rules_triggered]
        if not anomalies:
            anomalies = [f"Elevated risk detected within {modules_involved[0].replace('_', ' ')} module."]

        inferences = []
        if len(modules_involved) == 3:
            inferences.append(
                f"Coordinated cross-channel risk pattern: suspicious access on {primary_id} immediately preceded anomalous UPI origination into a connected mule network."
            )
        elif len(modules_involved) == 2:
            inferences.append(
                "Corroborated multi-module indicators increase investigative priority compared to isolated single-channel alerts."
            )
        else:
            inferences.append(
                "Single-channel anomaly pattern detected; requires verification to rule out benign exceptional activity."
            )

        recommended_steps = [
            f"Verify recent login & device legitimacy directly with holder of {primary_id} via independently verified channel.",
            "Audit full transaction chain across connected accounts and freeze/review pending downstream settlements per policy.",
            "Document investigator findings and assign formal resolution or escalation status.",
        ]

        explanation = build_explanation(
            summary=f"{title} — Overall Risk {overall_risk:.1f}/100 ({risk_level}), Correlation {correlation_score:.0f}/100, Confidence {confidence:.0%}.",
            observed_facts=observed_facts,
            anomalies_detected=anomalies,
            inferences=inferences,
            contributing_factors=[
                {
                    "factor": m.replace("_", " ").title(),
                    "value": f"Peak module score {module_peak[m]:.1f}/100",
                    "weight": round(module_peak[m], 1),
                }
                for m in modules_involved
            ]
            + [
                {"factor": cr["name"], "value": cr["detail"], "weight": cr["weight"]}
                for cr in correlation_rules_triggered
            ],
            recommended_actions=recommended_steps,
            uncertainty_notes=fp_notes,
        )

        # Upsert Investigation record
        existing_inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
        prev_status = existing_state.get(inv_id, {}).get("status", "New")
        prev_decision = existing_state.get(inv_id, {}).get("decision_summary")

        scenario_tag = next((t.scenario_tag for t in txs if t.scenario_tag), None) or next(
            (l.scenario_tag for l in logins if l.scenario_tag), None
        )

        if existing_inv:
            existing_inv.incident_title = title
            existing_inv.related_account_ids_json = json.dumps(sorted(related_accs))
            existing_inv.modules_involved_json = json.dumps(modules_involved)
            existing_inv.overall_risk_score = overall_risk
            existing_inv.risk_level = risk_level
            existing_inv.confidence = confidence
            existing_inv.correlation_score = correlation_score
            existing_inv.status = prev_status
            existing_inv.decision_summary = prev_decision
            existing_inv.summary_text = explanation["summary"]
            existing_inv.explanation_json = json.dumps(explanation)
            existing_inv.timeline_json = json.dumps(timeline)
            existing_inv.recommended_steps_json = json.dumps(recommended_steps)
            existing_inv.scenario_tag = scenario_tag
        else:
            inv = Investigation(
                id=inv_id,
                incident_title=title,
                primary_account_id=primary_id,
                related_account_ids_json=json.dumps(sorted(related_accs)),
                modules_involved_json=json.dumps(modules_involved),
                overall_risk_score=overall_risk,
                risk_level=risk_level,
                confidence=confidence,
                correlation_score=correlation_score,
                status=prev_status,
                decision_summary=prev_decision,
                summary_text=explanation["summary"],
                explanation_json=json.dumps(explanation),
                timeline_json=json.dumps(timeline),
                recommended_steps_json=json.dumps(recommended_steps),
                scenario_tag=scenario_tag,
            )
            db.add(inv)
        db.flush()

        for ev_item in evidences_payload:
            db.add(
                InvestigationEvidence(
                    investigation_id=inv_id,
                    module=ev_item["module"],
                    evidence_type=ev_item["evidence_type"],
                    reference_id=ev_item["reference_id"],
                    description=ev_item["description"],
                    severity=ev_item["severity"],
                    signal_weight=ev_item["signal_weight"],
                    reliability_score=ev_item["reliability_score"],
                    evidence_data_json=json.dumps(ev_item["data"]),
                )
            )

        if len(modules_involved) >= 2:
            db.add(
                FraudAlert(
                    id=f"ALT-CORR-{inv_id}",
                    module="cross_module",
                    account_id=primary_id,
                    title=title,
                    severity=risk_level,
                    risk_score=overall_risk,
                    confidence=confidence,
                    status=prev_status,
                    explanation_json=json.dumps(explanation),
                )
            )

        generated_investigations.append(
            {
                "id": inv_id,
                "primary_account_id": primary_id,
                "modules_involved": modules_involved,
                "overall_risk_score": overall_risk,
                "risk_level": risk_level,
                "correlation_score": correlation_score,
                "related_accounts": sorted(related_accs),
            }
        )

    # Clean up stale auto-generated investigations, while never deleting cases with notes/custom statuses
    keep_ids = seen_inv_ids | protected_inv_ids
    stale = (
        db.query(Investigation).filter(~Investigation.id.in_(keep_ids)).all()
        if keep_ids
        else db.query(Investigation).all()
    )
    for s in stale:
        db.delete(s)

    db.commit()
    return {
        "total_investigations": len(generated_investigations),
        "cross_module_incidents": sum(1 for i in generated_investigations if len(i["modules_involved"]) >= 2),
        "investigations": generated_investigations,
    }
