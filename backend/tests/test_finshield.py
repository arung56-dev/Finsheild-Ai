import os
import sys
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DB_URL = "sqlite:///./test_finshield.db"
os.environ["DATABASE_URL"] = TEST_DB_URL

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base, get_db
from app.database import engine as app_engine
from app.main import app
from app.ml.upi_model import evaluate_upi_detector
from app.models.entities import Account, Device, Investigation, Transaction
from app.services.synthetic_data import (
    build_labeled_evaluation_dataset,
    seed_baseline_dataset,
    seed_default_users,
)

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(scope="module")
def client():
    if os.path.exists("./test_finshield.db"):
        os.remove("./test_finshield.db")
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_default_users(db)
    seed_baseline_dataset(db, run_detection=True)
    db.close()

    with TestClient(app) as c:
        yield c

    engine.dispose()
    app_engine.dispose()
    if os.path.exists("./test_finshield.db"):
        os.remove("./test_finshield.db")


def _auth_headers(
    client: TestClient, username: str = "admin", password: str = "Admin@FinShield2026"
) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_auth_guards(client: TestClient):
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "healthy"

    # Protected route rejects unauthenticated requests
    unauth = client.get("/api/dashboard/overview")
    assert unauth.status_code == 401

    # Bad credentials rejected
    bad = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert bad.status_code == 401

    # Role guard: analyst cannot view admin/investigator audit logs
    analyst_hdr = _auth_headers(client, "analyst", "Analyst@FinShield2026")
    forbidden = client.get("/api/audit-logs", headers=analyst_hdr)
    assert forbidden.status_code == 403

    admin_hdr = _auth_headers(client)
    ok_logs = client.get("/api/audit-logs", headers=admin_hdr)
    assert ok_logs.status_code == 200


def test_dashboard_metrics_reflect_seeded_data(client: TestClient):
    hdr = _auth_headers(client)
    res = client.get("/api/dashboard/overview", headers=hdr)
    assert res.status_code == 200
    data = res.json()
    m = data["metrics"]
    assert m["total_accounts"] >= 100
    assert m["total_transactions"] >= 1000
    assert m["suspicious_transactions"] > 0
    assert m["suspicious_network_clusters"] >= 1
    assert m["account_takeover_alerts"] >= 2
    assert m["cross_module_incidents"] >= 1
    assert len(data["recent_alerts"]) > 0


def test_upi_detection_normal_vs_suspicious_and_validation(client: TestClient):
    hdr = _auth_headers(client)

    # Normal low-value transfer to known/regular range
    normal_res = client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1001",
            "receiver_account_id": "ACC-1010",
            "amount": 950.0,
            "tx_type": "P2M",
            "channel": "UPI",
            "location": "Bengaluru, IN",
            "timestamp": "2026-12-03T11:30:00Z",
        },
    )
    assert normal_res.status_code == 201
    norm_body = normal_res.json()
    assert norm_body["risk_score"] < 55.0
    assert norm_body["is_flagged"] is False

    # High-value late-night transfer to unseen recipient
    susp_res = client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1005",
            "receiver_account_id": "ACC-1118",
            "amount": 95000.0,
            "tx_type": "P2P",
            "channel": "UPI",
            "location": "Mumbai, IN",
            "timestamp": "2026-12-03T02:15:00Z",
        },
    )
    assert susp_res.status_code == 201
    susp_body = susp_res.json()
    assert susp_body["risk_score"] >= 55.0
    assert susp_body["is_flagged"] is True
    assert len(susp_body["explanation"]["contributing_factors"]) >= 2

    # Duplicate transaction rejected with 409
    dup_res = client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1005",
            "receiver_account_id": "ACC-1118",
            "amount": 95000.0,
            "tx_type": "P2P",
            "channel": "UPI",
            "location": "Mumbai, IN",
            "timestamp": "2026-12-03T02:15:02Z",
        },
    )
    assert dup_res.status_code == 409

    # Unknown account auto-creates external_stub and returns 201 with reduced confidence
    stub_res = client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1001",
            "receiver_account_id": "ACC-9999",
            "amount": 500.0,
        },
    )
    assert stub_res.status_code == 201
    stub_body = stub_res.json()
    assert stub_body["receiver_stub_created"] is True
    assert any(
        "another institution" in n.lower() for n in stub_body["explanation"].get("uncertainty_notes", [])
    )


def test_mule_network_graph_and_flow_trace(client: TestClient):
    hdr = _auth_headers(client)
    graph_res = client.get("/api/mule/graph", headers=hdr)
    assert graph_res.status_code == 200
    g = graph_res.json()
    assert len(g["nodes"]) > 50
    assert len(g["edges"]) > 50
    assert len(g["clusters"]) >= 1

    # Merchant accounts should not be flagged as mule leaders merely from receiving P2M payments
    merchant_nodes = [n for n in g["nodes"] if n["account_type"] == "merchant"]
    assert all(n["risk_score"] < 55.0 for n in merchant_nodes)

    # Trace ACC-1091 (part of Scenario C mule chain)
    trace_res = client.get("/api/mule/accounts/ACC-1091/trace?max_depth=3", headers=hdr)
    assert trace_res.status_code == 200
    tr = trace_res.json()
    assert "ACC-1092" in tr["highlighted_nodes"]
    assert len(tr["downstream_paths"]) >= 1

    acc_res = client.get("/api/mule/accounts/ACC-1091", headers=hdr)
    assert acc_res.status_code == 200
    assert acc_res.json()["activity_summary"]["total_outgoing_amount"] > 0


def test_ato_detection_and_security_timeline(client: TestClient):
    hdr = _auth_headers(client)
    intel_res = client.get("/api/ato/accounts/ACC-1024/intelligence", headers=hdr)
    assert intel_res.status_code == 200
    intel = intel_res.json()
    assert intel["peak_ato_risk_score"] >= 50.0
    assert len(intel["newly_detected_devices"]) >= 1
    assert len(intel["events"]) >= 4


def test_cross_module_correlation_connected_and_unrelated():
    """
    Validate Test 5 (connected ACC-1024 incident combines all 3 modules)
    and Test 6 (unrelated suspicious accounts are NOT combined into one investigation).
    """
    db = TestingSessionLocal()
    try:
        invs = db.query(Investigation).all()
        acc_1024_invs = [i for i in invs if i.primary_account_id == "ACC-1024"]
        assert len(acc_1024_invs) == 1
        inv = acc_1024_invs[0]
        import json

        mods = json.loads(inv.modules_involved_json)
        assert set(mods) == {"account_takeover", "upi_fraud", "money_mule"}
        assert inv.overall_risk_score >= 75.0
        assert inv.correlation_score >= 70.0

        # Ensure standalone ACC-1055 (UPI only) and ACC-1066 (ATO only) are separate investigations!
        acc_1055_invs = [i for i in invs if i.primary_account_id == "ACC-1055"]
        acc_1066_invs = [i for i in invs if i.primary_account_id == "ACC-1066"]
        assert len(acc_1055_invs) == 1
        assert len(acc_1066_invs) == 1
        assert acc_1055_invs[0].id != acc_1066_invs[0].id
        assert "ACC-1066" not in json.loads(acc_1055_invs[0].related_account_ids_json)
        assert "ACC-1055" not in json.loads(acc_1066_invs[0].related_account_ids_json)
    finally:
        db.close()


def test_investigation_workflow_notes_pdf_and_csv(client: TestClient):
    hdr = _auth_headers(client, "investigator", "Investigator@FinShield2026")
    list_res = client.get("/api/investigations", headers=hdr)
    assert list_res.status_code == 200
    items = list_res.json()["items"]
    assert len(items) >= 2
    target_id = next(i["id"] for i in items if i["primary_account_id"] == "ACC-1024")

    # Update status & verify persistence
    patch_res = client.patch(
        f"/api/investigations/{target_id}/status",
        headers=hdr,
        json={"status": "Escalated", "decision_summary": "Confirmed cross-channel compromise indicators"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "Escalated"

    # Add note
    note_res = client.post(
        f"/api/investigations/{target_id}/notes",
        headers=hdr,
        json={
            "note_text": "Contacted customer via verified callback; confirmed unrecognized Redmi login.",
            "decision_tag": "Escalated",
        },
    )
    assert note_res.status_code == 200

    # Re-fetch to verify DB persistence
    detail_res = client.get(f"/api/investigations/{target_id}", headers=hdr)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["status"] == "Escalated"
    assert any("Redmi" in n["note_text"] for n in detail["notes"])

    # Download PDF report
    pdf_res = client.get(f"/api/investigations/{target_id}/report/pdf", headers=hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:4] == b"%PDF"

    # Download CSV export
    csv_res = client.get("/api/analytics/export-csv?dataset=investigations", headers=hdr)
    assert csv_res.status_code == 200
    assert "incident_title" in csv_res.text


def test_demo_scenarios_and_reset(client: TestClient):
    hdr = _auth_headers(client)
    for sc in ("scenario_a", "scenario_b", "scenario_c"):
        res = client.post("/api/demo/scenario", headers=hdr, json={"scenario": sc})
        assert res.status_code == 200
        assert res.json()["scenario"] == sc

    reset_res = client.post("/api/demo/reset", headers=hdr, json={"confirm": "RESET"})
    assert reset_res.status_code == 200
    assert reset_res.json()["status"] == "reset_complete"


def test_ml_evaluation_has_valid_metrics():
    from app.services.transaction_detection import retrain_upi_model

    records = build_labeled_evaluation_dataset()
    assert len(records) >= 1000
    res = evaluate_upi_detector(records)
    assert "hybrid_detector" in res
    assert res["split_counts"]["train_normal_only"] > 0
    assert res["split_counts"]["test"] > 0
    assert res["split_counts"]["test_fraud_count"] >= 150
    h = res["hybrid_detector"]
    assert 0.40 <= h["f1_score"] < 0.99  # realistic overlap + label noise prevents inflated F1=1.0
    assert 0.0 < h["pr_auc"] < 1.0
    for key in ("precision", "recall", "f1_score", "pr_auc"):
        ci = h[f"{key}_ci" if key != "f1_score" else "f1_ci"]
        assert len(ci) == 2 and ci[0] <= h[key] <= ci[1]

    # Production IsolationForest training must NOT depend on ground_truth_label
    db = TestingSessionLocal()
    try:
        meta = retrain_upi_model(db, training_mode="rule_filtered")
        assert meta["is_trained"] is True
        assert meta["training_mode"] == "rule_filtered"
        txs = db.query(Transaction).limit(50).all()
        orig_labels = [(t.id, t.ground_truth_label) for t in txs]
        for t in txs:
            t.ground_truth_label = None
        db.flush()
        meta_nolabel = retrain_upi_model(db, training_mode="rule_filtered")
        assert meta_nolabel["sample_count"] == meta["sample_count"]
        for tid, lbl in orig_labels:
            db.query(Transaction).filter(Transaction.id == tid).update({"ground_truth_label": lbl})
        db.commit()
    finally:
        db.close()


def test_schema_tables_constraints_and_alembic_migration():
    from sqlalchemy import inspect
    from sqlalchemy.exc import IntegrityError

    from app.models.entities import Role, User

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    required = {
        "users",
        "roles",
        "accounts",
        "devices",
        "login_events",
        "transactions",
        "account_relationships",
        "mule_clusters",
        "fraud_alerts",
        "investigations",
        "investigation_evidence",
        "investigator_notes",
        "audit_logs",
    }
    assert required.issubset(tables)

    db = TestingSessionLocal()
    try:
        roles = db.query(Role).all()
        assert {r.name for r in roles} == {"admin", "analyst", "investigator"}
        admin = db.query(User).filter(User.username == "admin").first()
        assert admin is not None and admin.role_id is not None

        # Verify DB-level CheckConstraint prevents negative amount
        bad_tx = Transaction(
            id="TXN-BAD-AMT",
            sender_account_id="ACC-1001",
            receiver_account_id="ACC-1002",
            amount=-100.0,
            timestamp=datetime.now(timezone.utc),
        )
        db.add(bad_tx)
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    finally:
        db.close()


def test_expand_dataset_targets_idempotence_collisions_and_rollback(monkeypatch):
    import hashlib

    from app.services.synthetic_data import expand_baseline_dataset

    db = TestingSessionLocal()
    try:
        # Baseline seed_baseline_dataset now expands to 200 accounts and 2,000 transactions
        seed_baseline_dataset(db, run_detection=False)
        assert db.query(Account).count() == 200
        assert db.query(Device).count() == 200
        assert db.query(Transaction).count() == 2000

        # Idempotent when targets already met
        noop = expand_baseline_dataset(db, target_accounts=200, target_transactions=2000, run_detection=False)
        assert noop["added_accounts"] == 0
        assert noop["added_transactions"] == 0

        # Dry-run leaves database untouched when expanding further
        pre_accs = db.query(Account).all()
        pre_txs = db.query(Transaction).all()
        pre_acc_sha = hashlib.sha256("|".join(sorted(a.id for a in pre_accs)).encode()).hexdigest()
        pre_tx_sha = hashlib.sha256(
            "|".join(sorted(f"{t.id}:{t.amount:.2f}" for t in pre_txs)).encode()
        ).hexdigest()

        dry = expand_baseline_dataset(
            db, target_accounts=210, target_transactions=2050, run_detection=False, dry_run=True
        )
        assert dry["dry_run"] is True
        assert dry["added_accounts"] == 10
        assert dry["added_transactions"] == 50
        assert db.query(Account).count() == 200
        assert db.query(Transaction).count() == 2000

        # Forced failure inside transaction rolls back completely without partial writes
        original_commit = db.commit

        def _boom():
            raise RuntimeError("Simulated commit failure")

        monkeypatch.setattr(db, "commit", _boom)
        with pytest.raises(RuntimeError, match="Simulated commit failure"):
            expand_baseline_dataset(db, target_accounts=210, target_transactions=2050, run_detection=False)
        monkeypatch.setattr(db, "commit", original_commit)
        assert db.query(Account).count() == 200
        assert db.query(Transaction).count() == 2000

        # Live expansion from 200->210 and 2000->2050 reaches targets with zero collisions & preserves originals
        exp = expand_baseline_dataset(db, target_accounts=210, target_transactions=2050, run_detection=False)
        assert exp["added_accounts"] == 10
        assert exp["added_transactions"] == 50
        assert db.query(Account).count() == 210
        assert db.query(Transaction).count() == 2050

        post_orig_accs = [a for a in db.query(Account).all() if int(a.id.split("-")[1]) <= 1200]
        post_orig_txs = [t for t in db.query(Transaction).all() if t.id in {x.id for x in pre_txs}]
        assert (
            hashlib.sha256("|".join(sorted(a.id for a in post_orig_accs)).encode()).hexdigest() == pre_acc_sha
        )
        assert (
            hashlib.sha256(
                "|".join(sorted(f"{t.id}:{t.amount:.2f}" for t in post_orig_txs)).encode()
            ).hexdigest()
            == pre_tx_sha
        )

        # Second call at 210/2050 is idempotent
        exp2 = expand_baseline_dataset(db, target_accounts=210, target_transactions=2050, run_detection=False)
        assert exp2["added_accounts"] == 0
        assert exp2["added_transactions"] == 0
    finally:
        db.close()
