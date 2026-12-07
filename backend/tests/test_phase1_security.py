import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DB_URL = "sqlite:///./test_phase1.db"
os.environ["DATABASE_URL"] = TEST_DB_URL

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config import Settings
from app.database import Base, get_db
from app.database import engine as app_engine
from app.main import app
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
def p1_client():
    app.dependency_overrides[get_db] = override_get_db
    if os.path.exists("./test_phase1.db"):
        os.remove("./test_phase1.db")
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    seed_default_users(db)
    seed_baseline_dataset(db, run_detection=True)
    db.close()

    with TestClient(app) as c:
        yield c

    engine.dispose()
    app_engine.dispose()
    from app.utils.rate_limit import login_rate_limiter

    login_rate_limiter._attempts.clear()
    if os.path.exists("./test_phase1.db"):
        os.remove("./test_phase1.db")


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_production_rejects_weak_or_missing_secret():
    with pytest.raises(ValueError):
        Settings(_env_file=None, environment="production", secret_key="")
    with pytest.raises(ValueError):
        Settings(_env_file=None, environment="production", secret_key="too-short")
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            environment="production",
            secret_key="finshield-dev-local-secret-change-in-production-9f8e7d6c5b4a",
        )


def test_logout_revokes_token_via_jti_blacklist(p1_client: TestClient):
    res = _login(p1_client, "admin", "Admin@FinShield2026")
    assert res.status_code == 200
    token = res.json()["access_token"]
    hdr = {"Authorization": f"Bearer {token}"}

    me1 = p1_client.get("/api/auth/me", headers=hdr)
    assert me1.status_code == 200

    out = p1_client.post("/api/auth/logout", headers=hdr)
    assert out.status_code == 200

    me2 = p1_client.get("/api/auth/me", headers=hdr)
    assert me2.status_code == 401


def test_rbac_permissions_and_demo_reset_confirmation(p1_client: TestClient):
    analyst_tok = _login(p1_client, "analyst", "Analyst@FinShield2026").json()["access_token"]
    inv_tok = _login(p1_client, "investigator", "Investigator@FinShield2026").json()["access_token"]
    admin_tok = _login(p1_client, "admin", "Admin@FinShield2026").json()["access_token"]

    a_hdr = {"Authorization": f"Bearer {analyst_tok}"}
    i_hdr = {"Authorization": f"Bearer {inv_tok}"}
    adm_hdr = {"Authorization": f"Bearer {admin_tok}"}

    # Analyst cannot access demo controls or user management or escalate
    assert p1_client.post("/api/demo/run-all", headers=a_hdr).status_code == 403
    assert (
        p1_client.post("/api/demo/scenario", headers=a_hdr, json={"scenario": "scenario_a"}).status_code
        == 403
    )
    assert p1_client.post("/api/demo/reset", headers=a_hdr, json={"confirm": "RESET"}).status_code == 403
    assert p1_client.get("/api/users", headers=a_hdr).status_code == 403

    # Investigator cannot access demo controls or user management
    assert p1_client.post("/api/demo/run-all", headers=i_hdr).status_code == 403
    assert p1_client.post("/api/demo/reset", headers=i_hdr, json={"confirm": "RESET"}).status_code == 403
    assert p1_client.get("/api/users", headers=i_hdr).status_code == 403

    # Analyst cannot escalate investigation (requires escalate permission)
    invs = p1_client.get("/api/investigations", headers=a_hdr).json()["items"]
    inv_id = invs[0]["id"]
    assert (
        p1_client.patch(
            f"/api/investigations/{inv_id}/status",
            headers=a_hdr,
            json={"status": "Escalated"},
        ).status_code
        == 403
    )
    # Analyst CAN mark Under Review (investigate permission)
    assert (
        p1_client.patch(
            f"/api/investigations/{inv_id}/status",
            headers=a_hdr,
            json={"status": "Under Review"},
        ).status_code
        == 200
    )

    # Admin reset requires {"confirm": "RESET"}
    assert p1_client.post("/api/demo/reset", headers=adm_hdr).status_code == 422
    assert p1_client.post("/api/demo/reset", headers=adm_hdr, json={"confirm": "NO"}).status_code == 422
    assert p1_client.get("/api/users", headers=adm_hdr).status_code == 200


def test_login_rate_limiter_blocks_after_five_failures(p1_client: TestClient):
    for _ in range(5):
        r = _login(p1_client, "analyst", "WrongPassword123")
        assert r.status_code == 401
    blocked = _login(p1_client, "analyst", "WrongPassword123")
    assert blocked.status_code == 429


def test_default_environment_is_production_and_demo_disabled(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("ENABLE_DEMO_LOGIN", raising=False)
    monkeypatch.delenv("FINSHIELD_SECRET_KEY", raising=False)

    with pytest.raises(ValueError):
        Settings(_env_file=None)

    default_cfg = Settings(_env_file=None, secret_key="strong-test-secret-with-32-plus-chars")
    assert default_cfg.environment == "production"
    assert default_cfg.enable_demo_login is False
    assert default_cfg.demo_features_enabled is False


def test_demo_login_blocked_by_default(p1_client: TestClient, monkeypatch):
    import app.api.auth as auth_api

    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("ENABLE_DEMO_LOGIN", raising=False)
    prod_cfg = Settings(_env_file=None, secret_key="strong-test-secret-with-32-plus-chars")
    assert prod_cfg.environment == "production"
    assert prod_cfg.enable_demo_login is False
    monkeypatch.setattr(auth_api, "get_settings", lambda: prod_cfg)
    assert p1_client.post("/api/auth/demo-login?role=admin").status_code == 403

    dev_no_flag = Settings(
        _env_file=None,
        environment="development",
        enable_demo_login=False,
        secret_key="strong-test-secret-with-32-plus-chars",
    )
    monkeypatch.setattr(auth_api, "get_settings", lambda: dev_no_flag)
    assert p1_client.post("/api/auth/demo-login?role=admin").status_code == 403

    dev_enabled = Settings(
        _env_file=None,
        environment="development",
        enable_demo_login=True,
        secret_key="strong-test-secret-with-32-plus-chars",
    )
    monkeypatch.setattr(auth_api, "get_settings", lambda: dev_enabled)
    ok = p1_client.post("/api/auth/demo-login?role=admin")
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "admin"


def test_default_user_seeding_blocked_by_default(monkeypatch):
    import app.services.synthetic_data as syn
    from app.models.entities import Role, User

    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("ENABLE_DEMO_LOGIN", raising=False)

    seed_db = "./test_seed_guard.db"
    if os.path.exists(seed_db):
        os.remove(seed_db)
    guard_engine = create_engine(f"sqlite:///{seed_db}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=guard_engine)
    GuardSession = sessionmaker(bind=guard_engine)

    prod_cfg = Settings(_env_file=None, secret_key="strong-test-secret-with-32-plus-chars")
    assert prod_cfg.demo_features_enabled is False
    monkeypatch.setattr(syn, "get_settings", lambda: prod_cfg)
    db = GuardSession()
    try:
        syn.seed_default_users(db)
        assert db.query(Role).count() == 3
        assert db.query(User).count() == 0

        dev_no_flag = Settings(
            _env_file=None,
            environment="development",
            enable_demo_login=False,
            secret_key="strong-test-secret-with-32-plus-chars",
        )
        monkeypatch.setattr(syn, "get_settings", lambda: dev_no_flag)
        syn.seed_default_users(db)
        assert db.query(User).count() == 0
    finally:
        db.close()
        guard_engine.dispose()
        if os.path.exists(seed_db):
            os.remove(seed_db)


def test_nginx_headers_and_dockerfile_hardening():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    nginx_conf = (root / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    for expected_header in (
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
    ):
        assert expected_header in nginx_conf

    dockerfile = (root / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "USER appuser" in dockerfile
    assert "HEALTHCHECK" in dockerfile
