import os
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

TEST_DB_URL = "sqlite:///./test_phase3.db"
os.environ["DATABASE_URL"] = TEST_DB_URL

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base, get_db
from app.database import engine as app_engine
from app.main import app
from app.services.synthetic_data import expand_baseline_dataset, seed_baseline_dataset, seed_default_users

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False, "timeout": 30})


@event.listens_for(engine, "connect")
def _sqlite_pragma(dbapi_connection, _):
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=10000")
    cur.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def p3_client():
    app.dependency_overrides[get_db] = override_get_db
    if os.path.exists("./test_phase3.db"):
        os.remove("./test_phase3.db")
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_default_users(db)
    seed_baseline_dataset(db, run_detection=True)
    db.close()

    with TestClient(app) as c:
        yield c

    engine.dispose()
    app_engine.dispose()
    if os.path.exists("./test_phase3.db"):
        os.remove("./test_phase3.db")


def _adm_hdr(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin@FinShield2026"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_constraints_and_model_info_endpoints(p3_client: TestClient):
    hdr = _adm_hdr(p3_client)
    c_res = p3_client.get("/api/settings/constraints", headers=hdr)
    assert c_res.status_code == 200
    assert c_res.json()["risk_tiers"]["critical_min"] == 75.0

    m_res = p3_client.get("/api/upi/model-info", headers=hdr)
    assert m_res.status_code == 200
    assert "version" in m_res.json()

    retrain_res = p3_client.post("/api/upi/retrain", headers=hdr)
    assert retrain_res.status_code == 200
    assert retrain_res.json()["is_trained"] is True


def test_single_ingest_does_not_retrain_model(p3_client: TestClient, monkeypatch):
    from app.ml.upi_model import UPIAnomalyModel

    hdr = _adm_hdr(p3_client)
    # Ensure persisted model exists first
    p3_client.post("/api/upi/retrain", headers=hdr)

    def _forbid_fit(*args, **kwargs):
        raise AssertionError("IsolationForest.fit must NOT be called during single-transaction ingestion")

    monkeypatch.setattr(UPIAnomalyModel, "fit", _forbid_fit)
    res = p3_client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1001",
            "receiver_account_id": "ACC-1010",
            "amount": 1100.0,
            "tx_type": "P2M",
            "channel": "UPI",
        },
    )
    assert res.status_code == 201


def test_parallel_50_ingests_produce_unique_ids(p3_client: TestClient):
    hdr = _adm_hdr(p3_client)

    def _ingest_one(i: int):
        return p3_client.post(
            "/api/upi/transactions",
            headers=hdr,
            json={
                "sender_account_id": f"ACC-{1001 + (i % 10)}",
                "receiver_account_id": f"ACC-{1015 + (i % 10)}",
                "amount": 500.0 + i * 17.0,
                "tx_type": "P2P",
                "channel": "UPI",
            },
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(_ingest_one, range(50)))

    assert all(r.status_code == 201 for r in responses)
    ids = {r.json()["transaction_id"] for r in responses}
    assert len(ids) == 50


def test_cycle_truncation_returns_truncated_flag():
    import networkx as nx

    from app.services.mule_network_detection import _find_short_cycles

    g = nx.complete_graph(8, create_using=nx.DiGraph)
    cycles, truncated = _find_short_cycles(g, max_len=5, max_cycles=5, time_budget_seconds=2.0)
    assert sum(cycles.values()) > 0
    assert truncated is True


def test_relative_seed_clock_and_expand_compatibility(p3_client: TestClient):
    from datetime import datetime, timezone

    from app.models.entities import Account, Transaction

    db = TestingSessionLocal()
    try:
        latest_ts = db.query(Transaction.timestamp).order_by(Transaction.timestamp.desc()).first()[0]
        if latest_ts.tzinfo is None:
            latest_ts = latest_ts.replace(tzinfo=timezone.utc)
        age_hours = abs((datetime.now(timezone.utc) - latest_ts).total_seconds()) / 3600.0
        assert age_hours < 48.0

        res = expand_baseline_dataset(db, target_accounts=130, target_transactions=1200, run_detection=False)
        assert res["added_accounts"] >= 0
        assert db.query(Account).count() >= 130
        assert db.query(Transaction).count() >= 1200
    finally:
        db.close()


def test_joblib_safe_load_verifies_sha256(tmp_path):
    import json

    import numpy as np

    from app.ml.upi_model import UPIAnomalyModel

    model_path = tmp_path / "test_model.joblib"
    meta_path = tmp_path / "test_model.meta.json"
    rng = np.random.default_rng(7)
    x = rng.normal(0.0, 1.0, size=(30, 9))
    model = UPIAnomalyModel(contamination=0.05, random_state=42)
    model.fit(x, training_mode="rule_filtered")
    model.save(path=model_path, meta_path=meta_path)

    loaded = UPIAnomalyModel.load(path=model_path, meta_path=meta_path)
    assert loaded is not None and loaded.is_trained

    # Tamper with artifact bytes -> load must refuse
    model_path.write_bytes(model_path.read_bytes() + b"tampered")
    assert UPIAnomalyModel.load(path=model_path, meta_path=meta_path) is None

    # Restore valid model, tamper with meta hash -> load must refuse
    model.save(path=model_path, meta_path=meta_path)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["artifact_sha256"] = "0" * 64
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert UPIAnomalyModel.load(path=model_path, meta_path=meta_path) is None

    # Missing meta file -> load must refuse
    meta_path.unlink()
    assert UPIAnomalyModel.load(path=model_path, meta_path=meta_path) is None


def test_no_duplicate_accounts_route():
    from app.api import accounts as accounts_api
    from app.api import demo as demo_api
    from app.main import app

    assert not hasattr(demo_api, "list_accounts")
    assert [r for r in demo_api.router.routes if getattr(r, "path", None) == "/api/accounts"] == []
    acc_routes = [r for r in accounts_api.router.routes if getattr(r, "path", None) == "/api/accounts"]
    assert len(acc_routes) == 1

    schema = app.openapi()
    params = [p["name"] for p in schema["paths"]["/api/accounts"]["get"].get("parameters", [])]
    assert "page" in params and "page_size" in params


def test_csv_export_formula_injection_sanitized(p3_client: TestClient):
    from datetime import datetime, timezone

    from app.models.entities import Investigation
    from app.utils.csv_safety import sanitize_csv_cell

    assert sanitize_csv_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_csv_cell("normal_id") == "normal_id"

    hdr = _adm_hdr(p3_client)
    db = TestingSessionLocal()
    inv_id = "INV-CSV-INJ-TEST"
    try:
        db.add(
            Investigation(
                id=inv_id,
                incident_title='=HYPERLINK("http://evil","Click")',
                primary_account_id="ACC-1001",
                related_account_ids_json='["ACC-1001"]',
                modules_involved_json='["upi_fraud"]',
                overall_risk_score=75.0,
                risk_level="High",
                confidence=0.8,
                correlation_score=60.0,
                status="New",
                summary_text="+Formula test",
                explanation_json="{}",
                timeline_json="[]",
                recommended_steps_json="[]",
                created_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

        r1 = p3_client.get("/api/investigations/export", headers=hdr)
        assert r1.status_code == 200
        assert "'=HYPERLINK" in r1.text

        r2 = p3_client.get("/api/analytics/export-csv?dataset=investigations", headers=hdr)
        assert r2.status_code == 200
        assert "'=HYPERLINK" in r2.text
    finally:
        db.query(Investigation).filter(Investigation.id == inv_id).delete()
        db.commit()
        db.close()
