import io
import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DB_URL = "sqlite:///./test_phase2.db"
os.environ["DATABASE_URL"] = TEST_DB_URL

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.database import Base, get_db
from app.database import engine as app_engine
from app.main import app
from app.models.entities import Account
from app.services.synthetic_data import seed_baseline_dataset, seed_default_users

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def p2_client():
    app.dependency_overrides[get_db] = override_get_db
    if os.path.exists("./test_phase2.db"):
        os.remove("./test_phase2.db")
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_default_users(db)
    seed_baseline_dataset(db, run_detection=True)
    db.close()

    with TestClient(app) as c:
        yield c

    engine.dispose()
    app_engine.dispose()
    if os.path.exists("./test_phase2.db"):
        os.remove("./test_phase2.db")


def _hdr(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin@FinShield2026"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_unknown_receiver_creates_external_stub_and_splits_signals(p2_client: TestClient):
    hdr = _hdr(p2_client)
    res = p2_client.post(
        "/api/upi/transactions",
        headers=hdr,
        json={
            "sender_account_id": "ACC-1001",
            "receiver_account_id": "vendor.x@okicici",
            "amount": 1800.0,
            "tx_type": "P2P",
            "channel": "UPI",
            "location": "Bengaluru, IN",
        },
    )
    assert res.status_code == 201
    body = res.json()
    exp = body["explanation"]
    assert "sender_signals" in exp
    assert "counterparty_signals" in exp
    assert any("another institution" in n.lower() for n in exp.get("uncertainty_notes", []))
    assert body["confidence"] <= 0.78

    db = TestingSessionLocal()
    try:
        stub = db.query(Account).filter(Account.upi_id == "vendor.x@okicici").first()
        assert stub is not None
        assert stub.visibility == "external_stub"
        assert stub.bank_code == "ICICI"
        assert stub.holder_name == "Unknown"
    finally:
        db.close()


def test_csv_import_dry_run_and_commit_with_per_row_errors(p2_client: TestClient):
    hdr = _hdr(p2_client)
    csv_text = (
        "sender_account_id,receiver_account_id,amount,tx_type,channel,location\n"
        "ACC-1002,external.merchant@ybl,1500.00,P2P,UPI,Mumbai\n"
        "ACC-1002,ACC-1002,900.00,P2P,UPI,Mumbai\n"
        "ACC-1003,ACC-1004,-50,P2P,UPI,Delhi\n"
    )
    dry_res = p2_client.post(
        "/api/import/transactions?dry_run=true",
        headers=hdr,
        files={"file": ("sample.csv", io.BytesIO(csv_text.encode()), "text/csv")},
    )
    assert dry_res.status_code == 200
    dry_body = dry_res.json()
    assert dry_body["dry_run"] is True
    assert dry_body["valid_rows"] == 1
    assert len(dry_body["errors"]) == 2

    commit_res = p2_client.post(
        "/api/import/transactions?dry_run=false",
        headers=hdr,
        files={"file": ("sample.csv", io.BytesIO(csv_text.encode()), "text/csv")},
    )
    assert commit_res.status_code == 200
    assert commit_res.json()["imported_rows"] == 1
