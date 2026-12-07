import json
import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import networkx as nx
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.detection_config import get_detection_config
from app.models.entities import Account, AccountRelationship, FraudAlert, MuleCluster, Transaction
from app.utils.scoring import build_explanation, clamp_score, classify_risk

logger = logging.getLogger(__name__)
_NEIGHBORHOOD_WRITE_LOCK = threading.Lock()


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_transaction_graph(accounts: list[Account], transactions: list[Transaction]) -> nx.DiGraph:
    """Construct a directed NetworkX graph from actual persisted Account and Transaction records."""
    G = nx.DiGraph()
    for acc in accounts:
        G.add_node(
            acc.id,
            holder_name=acc.holder_name,
            account_type=acc.account_type,
            status=acc.status,
            home_location=acc.home_location,
            base_risk=acc.risk_score,
        )

    edge_map: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for tx in transactions:
        if tx.sender_account_id in G and tx.receiver_account_id in G:
            edge_map[(tx.sender_account_id, tx.receiver_account_id)].append(tx)

    for (src, dst), txs in edge_map.items():
        txs_sorted = sorted(txs, key=lambda t: _utc(t.timestamp))
        total_amt = sum(t.amount for t in txs_sorted)
        avg_amt = total_amt / len(txs_sorted)
        flagged_cnt = sum(1 for t in txs_sorted if t.is_flagged or t.risk_score >= 55.0)
        G.add_edge(
            src,
            dst,
            tx_count=len(txs_sorted),
            total_amount=round(total_amt, 2),
            avg_amount=round(avg_amt, 2),
            first_tx_at=_utc(txs_sorted[0].timestamp),
            last_tx_at=_utc(txs_sorted[-1].timestamp),
            flagged_count=flagged_cnt,
            tx_ids=[t.id for t in txs_sorted],
            timestamps=[_utc(t.timestamp) for t in txs_sorted],
            amounts=[t.amount for t in txs_sorted],
        )
    return G


def _find_short_cycles(
    G: nx.DiGraph,
    max_len: int | None = None,
    max_cycles: int | None = None,
    time_budget_seconds: float | None = None,
) -> tuple[dict[str, int], bool]:
    """
    Detect directed cycles of length 2..max_len within a bounded cycle count and time budget.
    Returns (node_cycle_counts, truncated).
    """
    cfg = get_detection_config().mule
    max_len = max_len if max_len is not None else cfg.max_cycle_length
    max_cycles = max_cycles if max_cycles is not None else cfg.cycle_max_count
    time_budget_seconds = (
        time_budget_seconds if time_budget_seconds is not None else cfg.cycle_time_budget_seconds
    )

    node_cycles: dict[str, int] = defaultdict(int)
    core_nodes = [
        n
        for n in G.nodes()
        if G.in_degree(n) >= 1 and G.out_degree(n) >= 1 and G.nodes[n].get("account_type") != "merchant"
    ]
    sub = G.subgraph(core_nodes)
    truncated = False
    deadline = time.monotonic() + time_budget_seconds

    try:
        gen = nx.simple_cycles(sub, length_bound=max_len)
    except TypeError:
        gen = (c for c in nx.simple_cycles(sub) if len(c) <= max_len)

    try:
        for idx, cycle in enumerate(gen):
            if idx >= max_cycles or time.monotonic() > deadline:
                truncated = True
                logger.warning(
                    "Cycle detection truncated (cycles=%d, budget=%.2fs, nodes=%d)",
                    idx,
                    time_budget_seconds,
                    sub.number_of_nodes(),
                )
                break
            for node in cycle:
                node_cycles[node] += 1
    except nx.NetworkXError as exc:
        logger.warning("NetworkX cycle enumeration interrupted: %s", exc)
        truncated = True

    return node_cycles, truncated


def _detect_rapid_forwarding(
    G: nx.DiGraph, transactions: list[Transaction]
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], float]]:
    """
    Identify rapid pass-through accounts where incoming funds are forwarded within 120 minutes
    at a similar magnitude (retention ratio 0.45..1.25).
    """
    incoming_by_acc: dict[str, list[Transaction]] = defaultdict(list)
    outgoing_by_acc: dict[str, list[Transaction]] = defaultdict(list)
    for tx in transactions:
        incoming_by_acc[tx.receiver_account_id].append(tx)
        outgoing_by_acc[tx.sender_account_id].append(tx)

    node_stats: dict[str, dict[str, Any]] = {}
    edge_min_delay: dict[tuple[str, str], float] = {}

    cfg_mule = get_detection_config().mule
    for node in G.nodes():
        ins = sorted(incoming_by_acc.get(node, []), key=lambda t: _utc(t.timestamp))
        outs = sorted(outgoing_by_acc.get(node, []), key=lambda t: _utc(t.timestamp))
        rapid_pairs = 0
        min_delay = None
        layered_sources = set()
        layered_targets = set()

        for tx_in in ins:
            t_in = _utc(tx_in.timestamp)
            for tx_out in outs:
                t_out = _utc(tx_out.timestamp)
                delay_min = (t_out - t_in).total_seconds() / 60.0
                if 0.0 < delay_min <= cfg_mule.rapid_hop_window_minutes:
                    ratio = tx_out.amount / max(tx_in.amount, 1.0)
                    if (
                        cfg_mule.rapid_hop_min_ratio <= ratio <= cfg_mule.rapid_hop_max_ratio
                        and tx_in.amount >= cfg_mule.rapid_hop_min_amount
                        and tx_out.amount >= cfg_mule.rapid_hop_min_amount
                    ):
                        rapid_pairs += 1
                        layered_sources.add(tx_in.sender_account_id)
                        layered_targets.add(tx_out.receiver_account_id)
                        if min_delay is None or delay_min < min_delay:
                            min_delay = delay_min
                        key = (node, tx_out.receiver_account_id)
                        if key not in edge_min_delay or delay_min < edge_min_delay[key]:
                            edge_min_delay[key] = round(delay_min, 2)

        in_total = sum(t.amount for t in ins)
        out_total = sum(t.amount for t in outs)
        passthrough_ratio = (
            (min(in_total, out_total) / max(in_total, out_total, 1.0)) if ins and outs else 0.0
        )

        node_stats[node] = {
            "rapid_forward_count": rapid_pairs,
            "min_hop_delay_minutes": round(min_delay, 2) if min_delay is not None else None,
            "layered_sources": len(layered_sources),
            "layered_targets": len(layered_targets),
            "total_in": round(in_total, 2),
            "total_out": round(out_total, 2),
            "passthrough_ratio": round(passthrough_ratio, 3),
        }

    return node_stats, edge_min_delay


def analyze_mule_network(db: Session) -> dict[str, Any]:
    """
    Run full NetworkX graph analysis, compute account & cluster risk scores,
    persist AccountRelationship & MuleCluster records, and generate explainable alerts.
    """
    accounts = db.query(Account).all()
    transactions = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    acc_map = {a.id: a for a in accounts}

    # Reset derived relationship/cluster/mule-alert state
    db.query(AccountRelationship).delete(synchronize_session=False)
    db.query(FraudAlert).filter(FraudAlert.module == "money_mule").delete(synchronize_session=False)
    db.query(MuleCluster).delete(synchronize_session=False)
    db.flush()

    if not accounts or not transactions:
        db.commit()
        return {"nodes": 0, "edges": 0, "clusters": [], "flagged_accounts": 0}

    G = build_transaction_graph(accounts, transactions)
    deg_cent = nx.degree_centrality(G) if G.number_of_nodes() > 1 else {n: 0.0 for n in G.nodes()}
    btw_cent = (
        nx.betweenness_centrality(G, normalized=True)
        if G.number_of_nodes() > 2
        else {n: 0.0 for n in G.nodes()}
    )
    try:
        pagerank = nx.pagerank(G, alpha=0.85) if G.number_of_edges() > 0 else {n: 0.0 for n in G.nodes()}
    except (nx.NetworkXException, ValueError, ZeroDivisionError) as exc:
        logger.warning("PageRank calculation fallback to zero: %s", exc)
        pagerank = {n: 0.0 for n in G.nodes()}

    cycle_counts, cycles_truncated = _find_short_cycles(G)
    flow_stats, edge_min_delay = _detect_rapid_forwarding(G, transactions)

    # Compute account-level network risk scores
    node_scores: dict[str, dict[str, Any]] = {}
    for node_id in G.nodes():
        acc = acc_map[node_id]
        in_deg = G.in_degree(node_id)
        out_deg = G.out_degree(node_id)
        btw = btw_cent.get(node_id, 0.0)
        deg_c = deg_cent.get(node_id, 0.0)
        pr = pagerank.get(node_id, 0.0)
        fs = flow_stats[node_id]
        cycles = cycle_counts.get(node_id, 0)

        score = 0.0
        patterns: list[str] = []
        factors: list[dict[str, Any]] = []

        # 1. Rapid fund forwarding (strongest behavioral mule indicator)
        if fs["rapid_forward_count"] >= 2:
            pts = min(35.0, 20.0 + 5.0 * fs["rapid_forward_count"])
            score += pts
            patterns.append("Rapid Fund Forwarding")
            factors.append(
                {
                    "factor": "Rapid Pass-Through Transfers",
                    "value": f"{fs['rapid_forward_count']} rapid hop(s), min delay {fs['min_hop_delay_minutes']} min",
                    "weight": pts,
                }
            )
        elif fs["rapid_forward_count"] == 1:
            pts = 15.0
            score += pts
            patterns.append("Fast Forwarding Hop")
            factors.append(
                {
                    "factor": "Fast Pass-Through Hop",
                    "value": f"1 hop in {fs['min_hop_delay_minutes']} min",
                    "weight": pts,
                }
            )

        # 2. Fan-in aggregation + outward distribution (classic collector / distributor)
        if in_deg >= 3 and out_deg >= 1 and fs["passthrough_ratio"] >= 0.45:
            pts = 22.0
            score += pts
            patterns.append("Multi-Source Aggregation & Forwarding")
            factors.append(
                {
                    "factor": "Multi-Source Fan-In with Outward Forwarding",
                    "value": f"in_degree={in_deg}, out_degree={out_deg}, pass-through={fs['passthrough_ratio']:.0%}",
                    "weight": pts,
                }
            )
        elif out_deg >= 3 and in_deg >= 1 and fs["passthrough_ratio"] >= 0.45:
            pts = 20.0
            score += pts
            patterns.append("Multi-Destination Distribution")
            factors.append(
                {
                    "factor": "Rapid Fan-Out Distribution",
                    "value": f"in_degree={in_deg}, out_degree={out_deg}, pass-through={fs['passthrough_ratio']:.0%}",
                    "weight": pts,
                }
            )

        # 3. Circular transaction patterns (significant only when paired with rapid forwarding or very tight pass-through)
        if cycles >= 1 and (
            fs["rapid_forward_count"] >= 1
            or (in_deg >= 3 and out_deg >= 3 and fs["passthrough_ratio"] >= 0.85)
        ):
            pts = min(28.0, 20.0 + 4.0 * (cycles - 1)) if fs["rapid_forward_count"] >= 1 else 12.0
            score += pts
            patterns.append("Circular Fund Movement")
            factors.append(
                {
                    "factor": "Circular Transaction Loop",
                    "value": f"Participates in {cycles} directed cycle(s)",
                    "weight": pts,
                }
            )

        # 4. Unusual bridge/betweenness centrality
        if btw >= 0.04 and (fs["rapid_forward_count"] >= 1 or in_deg >= 2 and out_deg >= 2):
            pts = 16.0
            score += pts
            patterns.append("High Intermediary Centrality")
            factors.append(
                {
                    "factor": "Elevated Betweenness Centrality",
                    "value": f"betweenness={btw:.4f}, degree_centrality={deg_c:.4f}",
                    "weight": pts,
                }
            )

        # 5. Dormant account suddenly active in transfers
        if acc.status == "dormant" and (in_deg >= 1 or out_deg >= 1):
            pts = 18.0
            score += pts
            patterns.append("Dormant Account Reactivation")
            factors.append(
                {
                    "factor": "Dormant Account Sudden Activity",
                    "value": f"Status='dormant' with {in_deg + out_deg} connected counterparties",
                    "weight": pts,
                }
            )

        # Never compute centrality-based risk for external_stub nodes as if fully observed
        if getattr(acc, "visibility", "full") == "external_stub":
            score = 0.0
            patterns = ["External Counterparty (Limited Visibility)"]
            factors = []

        # Guardrail against false-positive flagging of normal merchants purely on connectivity
        elif (
            acc.account_type == "merchant" and fs["rapid_forward_count"] == 0 and cycles == 0 and out_deg <= 1
        ):
            score = min(score, 20.0)

        final_node_score = clamp_score(score)
        node_scores[node_id] = {
            "account_id": node_id,
            "network_risk_score": final_node_score,
            "risk_level": classify_risk(final_node_score),
            "in_degree": in_deg,
            "out_degree": out_deg,
            "degree_centrality": round(deg_c, 4),
            "betweenness_centrality": round(btw, 4),
            "pagerank": round(pr, 4),
            "cycle_count": cycles,
            "patterns": patterns,
            "factors": factors,
            **fs,
        }

    # Persist AccountRelationship edges
    for src, dst, data in G.edges(data=True):
        src_score = node_scores[src]["network_risk_score"]
        dst_score = node_scores[dst]["network_risk_score"]
        hop_delay = edge_min_delay.get((src, dst))
        edge_tags: list[str] = []
        edge_risk = 0.25 * (src_score + dst_score) * 0.5
        if hop_delay is not None:
            edge_tags.append("rapid_hop")
            edge_risk += 35.0
        if data["flagged_count"] > 0:
            edge_tags.append("flagged_tx")
            edge_risk += 25.0
        if cycle_counts.get(src, 0) > 0 and cycle_counts.get(dst, 0) > 0:
            edge_tags.append("circular_path")
            edge_risk += 25.0
        if src_score >= 45.0 and dst_score >= 45.0:
            edge_tags.append("suspicious_corridor")
            edge_risk += 20.0

        rel = AccountRelationship(
            source_account_id=src,
            target_account_id=dst,
            tx_count=data["tx_count"],
            total_amount=data["total_amount"],
            avg_amount=data["avg_amount"],
            first_tx_at=data["first_tx_at"],
            last_tx_at=data["last_tx_at"],
            min_hop_delay_minutes=hop_delay,
            relationship_risk_score=clamp_score(edge_risk),
            pattern_tags_json=json.dumps(edge_tags),
        )
        db.add(rel)

    # Identify suspicious clusters via connected components of suspicious nodes & bridging edges
    suspicious_nodes = {n for n, info in node_scores.items() if info["network_risk_score"] >= 35.0}
    suspicious_edges = [
        (u, v)
        for u, v, d in G.edges(data=True)
        if (u in suspicious_nodes and v in suspicious_nodes)
        or ((u, v) in edge_min_delay and (u in suspicious_nodes or v in suspicious_nodes))
        or (cycle_counts.get(u, 0) > 0 and cycle_counts.get(v, 0) > 0)
    ]

    sub_undirected = nx.Graph()
    for u, v in suspicious_edges:
        sub_undirected.add_edge(u, v)

    # Use greedy modularity community detection within large components so unrelated groups stay separate
    raw_clusters: list[set[str]] = []
    for comp in nx.connected_components(sub_undirected):
        if len(comp) >= 7:
            sub_c = sub_undirected.subgraph(comp)
            try:
                comms = list(nx.community.greedy_modularity_communities(sub_c))
                for c in comms:
                    if len(c) >= 3:
                        raw_clusters.append(set(c))
            except (nx.NetworkXException, ValueError, ZeroDivisionError) as exc:
                logger.warning("Community detection fallback for component (%d nodes): %s", len(comp), exc)
                raw_clusters.append(set(comp))
        elif len(comp) >= 3:
            raw_clusters.append(set(comp))

    clusters_out: list[dict[str, Any]] = []
    for idx, comp_nodes in enumerate(sorted(raw_clusters, key=lambda c: len(c), reverse=True), start=1):
        ordered_nodes = sorted(comp_nodes)
        member_scores = [node_scores[n]["network_risk_score"] for n in ordered_nodes]
        avg_score = sum(member_scores) / len(member_scores)
        max_score = max(member_scores)
        all_patterns = sorted({p for n in ordered_nodes for p in node_scores[n]["patterns"]})

        # Compute cluster-level risk score factoring density & pattern diversity
        sub_g = G.subgraph(ordered_nodes)
        total_cluster_volume = sum(d["total_amount"] for _, _, d in sub_g.edges(data=True))
        total_edges_cnt = sub_g.number_of_edges()
        observed_edges_cnt = sum(
            1
            for u, v in sub_g.edges()
            if getattr(acc_map.get(u), "visibility", "full") == "full"
            and getattr(acc_map.get(v), "visibility", "full") == "full"
        )
        cluster_coverage = round(observed_edges_cnt / max(total_edges_cnt, 1), 3)
        pattern_bonus = min(18.0, 6.0 * len(all_patterns))
        cluster_risk = clamp_score(0.55 * max_score + 0.30 * avg_score + pattern_bonus)
        has_mule_behavior = any(
            node_scores[n]["rapid_forward_count"] >= 1 or acc_map[n].status == "dormant"
            for n in ordered_nodes
        )
        if cluster_risk < 40.0 or not all_patterns or not has_mule_behavior:
            continue

        cluster_id = f"CLU-{idx:03d}"
        risk_level = classify_risk(cluster_risk)
        centrality_summary = {
            "_cluster_coverage": cluster_coverage,
            **{
                n: {
                    "degree_centrality": node_scores[n]["degree_centrality"],
                    "betweenness_centrality": node_scores[n]["betweenness_centrality"],
                    "network_risk_score": node_scores[n]["network_risk_score"],
                }
                for n in ordered_nodes
            },
        }

        observed_facts = [
            f"Cluster {cluster_id} comprises {len(ordered_nodes)} connected accounts ({', '.join(ordered_nodes[:6])}{'...' if len(ordered_nodes) > 6 else ''}).",
            f"Observed {sub_g.number_of_edges()} directed transfer corridors totaling INR {total_cluster_volume:,.2f}.",
            f"Highest betweenness centrality node: {max(ordered_nodes, key=lambda n: node_scores[n]['betweenness_centrality'])}.",
        ]
        anomalies = [f"Pattern detected: {p}" for p in all_patterns]
        inferences = [
            "Graph topology and rapid temporal transfer sequences resemble layered money movement requiring investigator verification.",
            "Connectivity alone does not confirm illicit intent; correlate with account KYC, login anomalies, and source-of-funds.",
        ]
        recommended_actions = [
            "Trace upstream origination and downstream exit accounts for this cluster.",
            "Review device/IP overlap and login anomalies across cluster members.",
            "Assess whether intermediary accounts exhibit sudden dormant-to-active shifts.",
        ]
        explanation = build_explanation(
            summary=f"Cluster {cluster_id} flagged at {risk_level} network risk ({cluster_risk:.1f}/100) across {len(ordered_nodes)} accounts.",
            observed_facts=observed_facts,
            anomalies_detected=anomalies,
            inferences=inferences,
            contributing_factors=[
                {
                    "factor": p,
                    "value": f"Observed across cluster {cluster_id}",
                    "weight": round(cluster_risk / max(len(all_patterns), 1), 1),
                }
                for p in all_patterns
            ],
            recommended_actions=recommended_actions,
        )

        cluster_row = MuleCluster(
            id=cluster_id,
            cluster_name=f"Suspicious Network Cluster #{idx} ({all_patterns[0]})",
            network_risk_score=cluster_risk,
            risk_level=risk_level,
            account_ids_json=json.dumps(ordered_nodes),
            pattern_summary=", ".join(all_patterns),
            detected_patterns_json=json.dumps(all_patterns),
            centrality_metrics_json=json.dumps(centrality_summary),
            explanation_json=json.dumps(explanation),
        )
        db.add(cluster_row)
        db.flush()

        lead_account = max(ordered_nodes, key=lambda n: node_scores[n]["network_risk_score"])
        db.add(
            FraudAlert(
                id=f"ALT-MULE-{cluster_id}",
                module="money_mule",
                account_id=lead_account,
                cluster_id=cluster_id,
                title=f"Potential Mule Network {cluster_id} ({len(ordered_nodes)} accounts, INR {total_cluster_volume:,.0f})",
                severity=risk_level,
                risk_score=cluster_risk,
                confidence=0.84,
                status="New",
                explanation_json=json.dumps(explanation),
            )
        )

        clusters_out.append(
            {
                "id": cluster_id,
                "cluster_name": cluster_row.cluster_name,
                "network_risk_score": cluster_risk,
                "risk_level": risk_level,
                "account_ids": ordered_nodes,
                "patterns": all_patterns,
                "total_volume": round(total_cluster_volume, 2),
                "explanation": explanation,
            }
        )

    # Update account baseline risk_score softly if network risk is higher (kept distinct in correlation too)
    for acc in accounts:
        ns = node_scores.get(acc.id, {})
        net_s = ns.get("network_risk_score", 0.0)
        if net_s > acc.risk_score:
            acc.risk_score = net_s
            acc.risk_level = classify_risk(net_s)

    db.commit()
    flagged_accounts = sum(1 for info in node_scores.values() if info["network_risk_score"] >= 55.0)
    return {
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "clusters": clusters_out,
        "flagged_accounts": flagged_accounts,
        "truncated": cycles_truncated,
        "node_metrics": node_scores,
    }


def analyze_neighborhood(db: Session, account_a: str, account_b: str) -> dict[str, Any]:
    """
    Incremental 2-hop neighborhood graph analysis over the recent window (default 7 days).
    Used on single-transaction ingestion to avoid recomputing the full global graph.
    """
    cfg = get_detection_config().mule
    cutoff = datetime.now(timezone.utc) - timedelta(days=cfg.incremental_days)
    seeds = {account_a, account_b}

    hop1_txs = (
        db.query(Transaction)
        .filter(
            Transaction.timestamp >= cutoff,
            or_(Transaction.sender_account_id.in_(seeds), Transaction.receiver_account_id.in_(seeds)),
        )
        .all()
    )
    hop1_nodes = set(seeds)
    for t in hop1_txs:
        hop1_nodes.add(t.sender_account_id)
        hop1_nodes.add(t.receiver_account_id)

    hop2_txs = (
        db.query(Transaction)
        .filter(
            Transaction.timestamp >= cutoff,
            or_(
                Transaction.sender_account_id.in_(hop1_nodes),
                Transaction.receiver_account_id.in_(hop1_nodes),
            ),
        )
        .order_by(Transaction.timestamp.asc())
        .all()
    )
    local_nodes = set(hop1_nodes)
    for t in hop2_txs:
        local_nodes.add(t.sender_account_id)
        local_nodes.add(t.receiver_account_id)

    accounts = db.query(Account).filter(Account.id.in_(local_nodes)).all()
    acc_map = {a.id: a for a in accounts}
    G = build_transaction_graph(accounts, hop2_txs)
    cycle_counts, truncated = _find_short_cycles(G)
    flow_stats, edge_min_delay = _detect_rapid_forwarding(G, hop2_txs)

    # Refresh only local edges involving the two seed accounts safely under concurrency.
    with _NEIGHBORHOOD_WRITE_LOCK:
        for src, dst, data in G.edges(data=True):
            if src not in seeds and dst not in seeds:
                continue
            hop_delay = edge_min_delay.get((src, dst))
            edge_tags: list[str] = []
            edge_risk = 10.0
            if hop_delay is not None:
                edge_tags.append("rapid_hop")
                edge_risk += 35.0
            if data["flagged_count"] > 0:
                edge_tags.append("flagged_tx")
                edge_risk += 25.0
            if cycle_counts.get(src, 0) > 0 and cycle_counts.get(dst, 0) > 0:
                edge_tags.append("circular_path")
                edge_risk += 25.0

            rel = (
                db.query(AccountRelationship)
                .filter(
                    AccountRelationship.source_account_id == src,
                    AccountRelationship.target_account_id == dst,
                )
                .first()
            )
            if rel:
                rel.tx_count = data["tx_count"]
                rel.total_amount = data["total_amount"]
                rel.avg_amount = data["avg_amount"]
                rel.first_tx_at = data["first_tx_at"]
                rel.last_tx_at = data["last_tx_at"]
                rel.min_hop_delay_minutes = hop_delay
                rel.relationship_risk_score = clamp_score(edge_risk)
                rel.pattern_tags_json = json.dumps(edge_tags)
            else:
                try:
                    with db.begin_nested():
                        db.add(
                            AccountRelationship(
                                source_account_id=src,
                                target_account_id=dst,
                                tx_count=data["tx_count"],
                                total_amount=data["total_amount"],
                                avg_amount=data["avg_amount"],
                                first_tx_at=data["first_tx_at"],
                                last_tx_at=data["last_tx_at"],
                                min_hop_delay_minutes=hop_delay,
                                relationship_risk_score=clamp_score(edge_risk),
                                pattern_tags_json=json.dumps(edge_tags),
                            )
                        )
                        db.flush()
                except IntegrityError:
                    rel = (
                        db.query(AccountRelationship)
                        .filter(
                            AccountRelationship.source_account_id == src,
                            AccountRelationship.target_account_id == dst,
                        )
                        .first()
                    )
                    if rel:
                        rel.tx_count = data["tx_count"]
                        rel.total_amount = data["total_amount"]
                        rel.avg_amount = data["avg_amount"]
                        rel.first_tx_at = data["first_tx_at"]
                        rel.last_tx_at = data["last_tx_at"]
                        rel.min_hop_delay_minutes = hop_delay
                        rel.relationship_risk_score = clamp_score(edge_risk)
                        rel.pattern_tags_json = json.dumps(edge_tags)

        for aid in seeds:
            acc = acc_map.get(aid)
            if acc and getattr(acc, "visibility", "full") != "external_stub":
                fs = flow_stats.get(aid, {})
                if fs.get("rapid_forward_count", 0) >= 2:
                    acc.risk_score = max(acc.risk_score, 60.0)
                    acc.risk_level = classify_risk(acc.risk_score)

        db.commit()
    return {
        "mode": "incremental_neighborhood",
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "truncated": truncated,
    }


def get_network_graph_payload(db: Session, min_risk: float = 0.0) -> dict[str, Any]:
    """Return interactive graph nodes, edges, clusters, and centrality metrics backed by DB state."""
    accounts = db.query(Account).all()
    transactions = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    relationships = db.query(AccountRelationship).all()
    clusters = db.query(MuleCluster).all()

    G = build_transaction_graph(accounts, transactions)
    btw = (
        nx.betweenness_centrality(G, normalized=True)
        if G.number_of_nodes() > 2
        else {n: 0.0 for n in G.nodes()}
    )
    deg = nx.degree_centrality(G) if G.number_of_nodes() > 1 else {n: 0.0 for n in G.nodes()}
    flow_stats, _ = _detect_rapid_forwarding(G, transactions)
    cycle_counts, cycles_truncated = _find_short_cycles(G)

    cluster_membership: dict[str, str] = {}
    parsed_clusters = []
    for clu in clusters:
        acc_ids = json.loads(clu.account_ids_json)
        for aid in acc_ids:
            cluster_membership[aid] = clu.id
        parsed_clusters.append(
            {
                "id": clu.id,
                "cluster_name": clu.cluster_name,
                "network_risk_score": clu.network_risk_score,
                "risk_level": clu.risk_level,
                "account_ids": acc_ids,
                "patterns": json.loads(clu.detected_patterns_json),
                "coverage": json.loads(clu.centrality_metrics_json).get("_cluster_coverage", 1.0),
                "explanation": json.loads(clu.explanation_json),
            }
        )

    # Include nodes matching risk filter OR participating in a cluster OR connected to filtered nodes
    nodes_list = []
    included_ids = set()
    for acc in accounts:
        fs = flow_stats.get(acc.id, {})
        effective_risk = acc.risk_score
        if effective_risk >= min_risk or acc.id in cluster_membership:
            included_ids.add(acc.id)

    # If min_risk > 0, limit to connected relevant accounts so graph stays focused
    if min_risk == 0.0:
        included_ids = {acc.id for acc in accounts if G.degree(acc.id) > 0}

    for acc in accounts:
        if acc.id not in included_ids:
            continue
        fs = flow_stats.get(acc.id, {})
        nodes_list.append(
            {
                "id": acc.id,
                "holder_name": acc.holder_name,
                "upi_id": acc.upi_id,
                "account_type": acc.account_type,
                "status": acc.status,
                "home_location": acc.home_location,
                "visibility": getattr(acc, "visibility", "full"),
                "bank_code": getattr(acc, "bank_code", None),
                "data_source": getattr(acc, "data_source", "simulated"),
                "risk_score": acc.risk_score,
                "risk_level": acc.risk_level,
                "cluster_id": cluster_membership.get(acc.id),
                "in_degree": G.in_degree(acc.id) if acc.id in G else 0,
                "out_degree": G.out_degree(acc.id) if acc.id in G else 0,
                "degree_centrality": round(deg.get(acc.id, 0.0), 4),
                "betweenness_centrality": round(btw.get(acc.id, 0.0), 4),
                "total_in": fs.get("total_in", 0.0),
                "total_out": fs.get("total_out", 0.0),
                "rapid_forward_count": fs.get("rapid_forward_count", 0),
                "min_hop_delay_minutes": fs.get("min_hop_delay_minutes"),
                "cycle_count": cycle_counts.get(acc.id, 0),
            }
        )

    edges_list = []
    for rel in relationships:
        if rel.source_account_id in included_ids and rel.target_account_id in included_ids:
            edges_list.append(
                {
                    "id": f"{rel.source_account_id}->{rel.target_account_id}",
                    "source": rel.source_account_id,
                    "target": rel.target_account_id,
                    "tx_count": rel.tx_count,
                    "total_amount": rel.total_amount,
                    "avg_amount": rel.avg_amount,
                    "min_hop_delay_minutes": rel.min_hop_delay_minutes,
                    "relationship_risk_score": rel.relationship_risk_score,
                    "pattern_tags": json.loads(rel.pattern_tags_json),
                }
            )

    return {
        "nodes": nodes_list,
        "edges": edges_list,
        "clusters": parsed_clusters,
        "truncated": cycles_truncated,
    }


def trace_account_flow(db: Session, account_id: str, max_depth: int = 3) -> dict[str, Any]:
    """Trace incoming upstream and outgoing downstream money flow paths for an account."""
    accounts = db.query(Account).all()
    transactions = db.query(Transaction).order_by(Transaction.timestamp.asc()).all()
    G = build_transaction_graph(accounts, transactions)

    if account_id not in G:
        return {
            "account_id": account_id,
            "upstream_paths": [],
            "downstream_paths": [],
            "highlighted_nodes": [],
            "highlighted_edges": [],
        }

    highlighted_nodes = {account_id}
    highlighted_edges: set[str] = set()
    downstream_paths: list[dict[str, Any]] = []
    upstream_paths: list[dict[str, Any]] = []

    # BFS downstream
    queue: list[tuple[str, list[str], float]] = [(account_id, [account_id], 0.0)]
    while queue and len(downstream_paths) < 25:
        curr, path, vol = queue.pop(0)
        if len(path) - 1 >= max_depth:
            continue
        for nxt in G.successors(curr):
            if nxt in path:
                continue
            edge_data = G.get_edge_data(curr, nxt)
            amt = edge_data["total_amount"]
            new_path = path + [nxt]
            highlighted_nodes.update(new_path)
            highlighted_edges.add(f"{curr}->{nxt}")
            downstream_paths.append(
                {
                    "path": new_path,
                    "hops": len(new_path) - 1,
                    "last_hop_amount": amt,
                    "last_tx_at": edge_data["last_tx_at"].isoformat(),
                }
            )
            queue.append((nxt, new_path, vol + amt))

    # BFS upstream
    up_queue: list[tuple[str, list[str]]] = [(account_id, [account_id])]
    while up_queue and len(upstream_paths) < 25:
        curr, path = up_queue.pop(0)
        if len(path) - 1 >= max_depth:
            continue
        for prev in G.predecessors(curr):
            if prev in path:
                continue
            edge_data = G.get_edge_data(prev, curr)
            new_path = [prev] + path
            highlighted_nodes.update(new_path)
            highlighted_edges.add(f"{prev}->{curr}")
            upstream_paths.append(
                {
                    "path": new_path,
                    "hops": len(new_path) - 1,
                    "first_hop_amount": edge_data["total_amount"],
                    "first_tx_at": edge_data["first_tx_at"].isoformat(),
                }
            )
            up_queue.append((prev, new_path))

    return {
        "account_id": account_id,
        "upstream_paths": upstream_paths,
        "downstream_paths": downstream_paths,
        "highlighted_nodes": sorted(highlighted_nodes),
        "highlighted_edges": sorted(highlighted_edges),
    }
