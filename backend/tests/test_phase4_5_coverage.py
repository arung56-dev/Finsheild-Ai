import io
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DB_URL = "sqlite:///./test_phase4_5.db"
os.environ["DATABASE_URL"] = TEST_DB_URL

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base, get_db
from app.database import engine as app_engine
from app.main import app
from app.ml.upi_model import compute_rule_stat_score_split
from app.models.entities import Account, Device, LoginEvent, Transaction
from app.services.account_takeover_detection import (
    get_account_security_timeline,
    score_login_event,
)
from app.services.fraud_correlation import run_cross_module_correlation
from app.services.import_service import import_accounts_csv, import_transactions_csv
from app.services.mule_network_detection import analyze_mule_network, trace_account_flow
from app.services.synthetic_data import seed_baseline_dataset, seed_default_users
from app.services.transaction_detection import _index_transactions, extract_transaction_features

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False, "timeout": 30})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def p45_client():
    app.dependency_overrides[get_db] = override_get_db
    if os.path.exists("./test_phase4_5.db"):
        os.remove("./test_phase4_5.db")
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_default_users(db)
    seed_baseline_dataset(db, run_detection=True)
    db.close()

    with TestClient(app) as c:
        yield c

    engine.dispose()
    app_engine.dispose()
    if os.path.exists("./test_phase4_5.db"):
        os.remove("./test_phase4_5.db")


def _login_hdr(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_unit_detectors_upi_ato_mule_correlation(p45_client: TestClient):
    db = TestingSessionLocal()
    try:
        now = datetime.now(timezone.utc)
        sender = db.query(Account).filter(Account.id == "ACC-1001").first()
        receiver = db.query(Account).filter(Account.id == "ACC-1010").first()
        assert sender and receiver

        # 1. UPI detector unit test (anomalous high-amount late-night burst)
        anomaly_tx = Transaction(
            id="TXN-UNIT-ANOM",
            sender_account_id=sender.id,
            receiver_account_id=receiver.id,
            amount=180000.0,
            timestamp=now.replace(hour=2, minute=15),
            tx_type="P2P",
            channel="UPI",
            location="Delhi, IN",
            device_fingerprint="FP-UNKNOWN-UNIT",
        )
        all_txs = db.query(Transaction).all()
        by_sender, by_party = _index_transactions(all_txs)
        prior_sender_txs = by_sender.get(sender.id, [])
        feat, _ = extract_transaction_features(anomaly_tx, sender, receiver, by_sender, by_party)
        rule_score, factors, s_sig, c_sig = compute_rule_stat_score_split(
            feat, sender_visibility="full", receiver_visibility="full"
        )
        assert rule_score > 40.0
        assert feat["amount_ratio"] > 5.0
        assert s_sig["available"] is True
        assert c_sig["available"] is True
        assert len(factors) >= 2

        # 2. ATO detector unit test (improbable travel + unrecognized device + failed burst)
        known_devs = db.query(Device).filter(Device.account_id == sender.id).all()
        acc_logins = db.query(LoginEvent).filter(LoginEvent.account_id == sender.id).all()
        rogue_login = LoginEvent(
            id="LOG-UNIT-ROGUE",
            account_id=sender.id,
            timestamp=now,
            device_fingerprint="FP-ROGUE-UNIT",
            device_name="Unknown Pixel",
            browser="Firefox 125",
            ip_address="185.220.10.2",
            approx_location="Delhi, IN",
            latitude=28.6139,
            longitude=77.2090,
            login_status="success",
            auth_method="password",
        )
        ato_res = score_login_event(rogue_login, sender, known_devs, acc_logins, prior_sender_txs)
        assert ato_res["risk_score"] >= 30.0
        assert ato_res["explanation"]["metrics"]["is_new_device"] is True

        timeline = get_account_security_timeline(db, sender.id)
        assert timeline["account_id"] == sender.id
        assert len(timeline["devices"]) >= 1

        # 3. Money Mule detector + flow trace unit test
        mule_res = analyze_mule_network(db)
        assert mule_res["nodes"] >= 100
        flow = trace_account_flow(db, "ACC-1091", max_depth=3)
        assert flow["account_id"] == "ACC-1091"

        # 4. Cross-module correlation unit test
        corr = run_cross_module_correlation(db, preserve_existing_notes=True)
        assert corr["total_investigations"] >= 1
    finally:
        db.close()


def test_alert_queue_account_360_and_role_permissions(p45_client: TestClient):
    analyst_hdr = _login_hdr(p45_client, "analyst", "Analyst@FinShield2026")
    inv_hdr = _login_hdr(p45_client, "investigator", "Investigator@FinShield2026")
    admin_hdr = _login_hdr(p45_client, "admin", "Admin@FinShield2026")

    # Alert queue listing + assignees
    q_res = p45_client.get("/api/alerts?page=1&page_size=10", headers=analyst_hdr)
    assert q_res.status_code == 200
    payload = q_res.json()
    assert payload["kpis"]["open_count"] >= 1
    assert len(payload["items"]) >= 1
    alert_id = payload["items"][0]["id"]

    assignees_res = p45_client.get("/api/alerts/assignees", headers=analyst_hdr)
    assert assignees_res.status_code == 200
    assert len(assignees_res.json()["items"]) >= 3

    # Analyst can assign and move to Under Review
    assign_res = p45_client.patch(
        f"/api/alerts/{alert_id}/assign",
        headers=analyst_hdr,
        json={"assigned_to_id": assignees_res.json()["items"][0]["id"]},
    )
    assert assign_res.status_code == 200

    review_res = p45_client.post(
        "/api/alerts/bulk-status",
        headers=analyst_hdr,
        json={"alert_ids": [alert_id], "status": "Under Review"},
    )
    assert review_res.status_code == 200

    # Analyst gets 403 on Escalated & Resolved bulk status, audit logs, retrain, user list
    assert (
        p45_client.post(
            "/api/alerts/bulk-status",
            headers=analyst_hdr,
            json={"alert_ids": [alert_id], "status": "Escalated"},
        ).status_code
        == 403
    )
    assert (
        p45_client.post(
            "/api/alerts/bulk-status",
            headers=analyst_hdr,
            json={"alert_ids": [alert_id], "status": "Resolved"},
        ).status_code
        == 403
    )
    assert p45_client.get("/api/audit-logs", headers=analyst_hdr).status_code == 403
    assert p45_client.get("/api/users", headers=analyst_hdr).status_code == 403
    assert p45_client.post("/api/upi/retrain", headers=analyst_hdr).status_code == 403

    # Investigator can Escalate & view audit logs, but gets 403 on admin endpoints
    assert (
        p45_client.post(
            "/api/alerts/bulk-status",
            headers=inv_hdr,
            json={"alert_ids": [alert_id], "status": "Escalated"},
        ).status_code
        == 200
    )
    assert p45_client.get("/api/audit-logs", headers=inv_hdr).status_code == 200
    assert p45_client.get("/api/users", headers=inv_hdr).status_code == 403

    # Admin can access /api/users
    assert p45_client.get("/api/users", headers=admin_hdr).status_code == 200

    # Account directory + Account 360 + exports
    acc_dir = p45_client.get("/api/accounts?page=1&page_size=10", headers=analyst_hdr)
    assert acc_dir.status_code == 200
    assert acc_dir.json()["pagination"]["total"] >= 120

    acc360 = p45_client.get("/api/accounts/ACC-1024/360", headers=analyst_hdr)
    assert acc360.status_code == 200
    d360 = acc360.json()
    assert d360["account"]["id"] == "ACC-1024"
    assert len(d360["mini_graph"]["nodes"]) >= 2

    assert p45_client.get("/api/accounts/ACC-DOES-NOT-EXIST/360", headers=analyst_hdr).status_code == 404
    assert p45_client.get("/api/investigations/export", headers=analyst_hdr).status_code == 200
    assert (
        p45_client.get("/api/analytics/export-csv?dataset=transactions", headers=analyst_hdr).status_code
        == 200
    )


def test_10000_row_csv_import_validation_and_dry_run(p45_client: TestClient):
    admin_hdr = _login_hdr(p45_client, "admin", "Admin@FinShield2026")
    db = TestingSessionLocal()
    before_tx_cnt = db.query(Transaction).count()
    db.close()

    # Build 10,000 valid CSV rows + 3 invalid rows (negative amount, self-transfer, bad date)
    lines = ["sender_account_id,receiver_account_id,amount,tx_type,channel,location,timestamp"]
    base_ts = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    for i in range(10000):
        s_acc = f"ACC-{1001 + (i % 40)}"
        r_acc = f"ACC-{1045 + (i % 40)}"
        ts_str = (base_ts + timedelta(minutes=i)).isoformat()
        lines.append(f"{s_acc},{r_acc},{250.0 + (i % 500):.2f},P2P,UPI,Mumbai,{ts_str}")

    lines.append("ACC-1001,ACC-1002,-50,P2P,UPI,Mumbai,2026-11-01T10:00:00Z")
    lines.append("ACC-1001,ACC-1001,500,P2P,UPI,Mumbai,2026-11-01T10:00:00Z")
    lines.append("ACC-1001,ACC-1002,badamt,P2P,UPI,Mumbai,not-a-timestamp")
    csv_bytes = "\n".join(lines).encode("utf-8")

    # Dry-run 10,003 rows
    dry_res = p45_client.post(
        "/api/import/transactions?dry_run=true&data_source=scale_csv_test",
        headers=admin_hdr,
        files={"file": ("ten_k.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert dry_res.status_code == 200, dry_res.text
    dry_json = dry_res.json()
    assert dry_json["total_rows"] == 10003
    assert dry_json["valid_rows"] == 10000
    assert dry_json["error_count"] == 3
    assert dry_json["imported_rows"] == 0

    db = TestingSessionLocal()
    assert db.query(Transaction).count() == before_tx_cnt
    db.close()

    # Live service commit with clean valid 10,000 rows (plus 3 errors skipped cleanly)
    db = TestingSessionLocal()
    try:
        live_res = import_transactions_csv(
            db, io.BytesIO(csv_bytes), dry_run=False, data_source="scale_csv_test"
        )
        assert live_res["imported_rows"] == 10000
        assert live_res["error_count"] == 3
        assert db.query(Transaction).count() == before_tx_cnt + 10000

        acc_csv = (
            "id,upi_id,holder_name,account_type,home_location,visibility,bank_code\n"
            "ACC-CSV-001,csv.user@okfinshield,CSV User,savings,Mumbai,full,FIN\n"
            ",bad.row@okfinshield,Missing ID,savings,Mumbai,full,FIN\n"
        ).encode("utf-8")
        acc_res = import_accounts_csv(db, io.BytesIO(acc_csv), dry_run=False, data_source="scale_csv_test")
        assert acc_res["imported_rows"] == 1
        assert acc_res["error_count"] == 1
    finally:
        db.close()


def test_alembic_upgrade_from_empty_sqlite_db_to_head():
    mig_db = os.path.abspath("./test_alembic_empty.db")
    if os.path.exists(mig_db):
        os.remove(mig_db)

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{mig_db}"
    env["ENVIRONMENT"] = "development"
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Alembic stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"

    mig_engine = create_engine(f"sqlite:///{mig_db}")
    from sqlalchemy import inspect as sa_inspect

    tables = set(sa_inspect(mig_engine).get_table_names())
    assert {"accounts", "transactions", "token_blacklist", "fraud_alerts", "investigations"}.issubset(tables)
    mig_engine.dispose()
    if os.path.exists(mig_db):
        os.remove(mig_db)
