import random
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import (
    Account,
    AccountRelationship,
    Device,
    FraudAlert,
    Investigation,
    InvestigationEvidence,
    InvestigatorNote,
    LoginEvent,
    MuleCluster,
    Role,
    Transaction,
    User,
)
from app.services.account_takeover_detection import run_ato_detection_all
from app.services.fraud_correlation import run_cross_module_correlation
from app.services.mule_network_detection import analyze_mule_network
from app.services.transaction_detection import run_upi_detection_all
from app.utils.security import hash_password
from app.utils.stats_cache import invalidate_tx_stats_cache

CITIES = [
    ("Mumbai, IN", 19.0760, 72.8777),
    ("Bengaluru, IN", 12.9716, 77.5946),
    ("Delhi, IN", 28.6139, 77.2090),
    ("Hyderabad, IN", 17.3850, 78.4867),
    ("Pune, IN", 18.5204, 73.8567),
    ("Chennai, IN", 13.0827, 80.2707),
    ("Kolkata, IN", 22.5726, 88.3639),
    ("Ahmedabad, IN", 23.0225, 72.5714),
]

FIRST_NAMES = [
    "Aarav",
    "Ananya",
    "Vikram",
    "Priya",
    "Rohan",
    "Neha",
    "Karthik",
    "Sneha",
    "Arjun",
    "Meera",
    "Siddharth",
    "Divya",
    "Rahul",
    "Pooja",
    "Aditya",
    "Kavya",
    "Nikhil",
    "Ishita",
    "Manish",
    "Riya",
    "Suresh",
    "Tanvi",
    "Harsh",
    "Shreya",
]
LAST_NAMES = [
    "Sharma",
    "Patel",
    "Verma",
    "Nair",
    "Reddy",
    "Iyer",
    "Gupta",
    "Mehta",
    "Kulkarni",
    "Joshi",
    "Malhotra",
    "Bansal",
    "Chopra",
    "Desai",
    "Sinha",
    "Rao",
]
DEVICES = [
    ("Pixel 8", "Android 14", "Chrome Mobile"),
    ("iPhone 15", "iOS 17", "Safari Mobile"),
    ("OnePlus 12", "Android 14", "Chrome Mobile"),
    ("Galaxy S24", "Android 14", "Samsung Internet"),
    ("MacBook Air", "macOS 14", "Chrome 124"),
]


def seed_default_users(db: Session) -> None:
    """Create initial roles and demo user accounts with scrypt salted hashes if missing."""
    import json

    role_defs = [
        (
            "admin",
            "Platform Administrator with full configuration, demo scenario, user management, and audit access",
            [
                "read",
                "analyze",
                "investigate",
                "notes",
                "escalate",
                "resolve",
                "audit_logs",
                "demo_control",
                "user_management",
            ],
        ),
        (
            "analyst",
            "Fraud Analyst responsible for transaction/login review and case triage",
            ["read", "analyze", "investigate", "notes"],
        ),
        (
            "investigator",
            "Lead Investigator authorized for case escalation, resolution, PDF dossiers, and audit review",
            ["read", "analyze", "investigate", "notes", "escalate", "resolve", "audit_logs"],
        ),
    ]
    roles_by_name: dict[str, Role] = {}
    for rname, desc, perms in role_defs:
        r_obj = db.query(Role).filter(Role.name == rname).first()
        if not r_obj:
            r_obj = Role(name=rname, description=desc, permissions_json=json.dumps(perms))
            db.add(r_obj)
            db.flush()
        else:
            r_obj.permissions_json = json.dumps(perms)
        roles_by_name[rname] = r_obj

    settings = get_settings()
    if not settings.demo_features_enabled:
        db.commit()
        return

    defaults = [
        ("admin", "admin@finshield.ai", "Arjun Rao (Security Lead)", "Admin@FinShield2026", "admin"),
        ("analyst", "analyst@finshield.ai", "Meera Nair (Fraud Analyst)", "Analyst@FinShield2026", "analyst"),
        (
            "investigator",
            "investigator@finshield.ai",
            "Vikram Desai (Lead Investigator)",
            "Investigator@FinShield2026",
            "investigator",
        ),
    ]
    for uname, email, full_name, pwd, role in defaults:
        existing = db.query(User).filter(User.username == uname).first()
        if not existing:
            db.add(
                User(
                    username=uname,
                    email=email,
                    full_name=full_name,
                    hashed_password=hash_password(pwd),
                    role=role,
                    role_id=roles_by_name[role].id,
                    is_active=True,
                )
            )
        elif existing.role_id is None:
            existing.role_id = roles_by_name[existing.role].id
    db.commit()


def clear_telemetry_tables(db: Session) -> None:
    db.query(InvestigationEvidence).delete(synchronize_session=False)
    db.query(InvestigatorNote).delete(synchronize_session=False)
    db.query(Investigation).delete(synchronize_session=False)
    db.query(FraudAlert).delete(synchronize_session=False)
    db.query(AccountRelationship).delete(synchronize_session=False)
    db.query(MuleCluster).delete(synchronize_session=False)
    db.query(Transaction).delete(synchronize_session=False)
    db.query(LoginEvent).delete(synchronize_session=False)
    db.query(Device).delete(synchronize_session=False)
    db.query(Account).delete(synchronize_session=False)
    db.commit()
    invalidate_tx_stats_cache()


def seed_baseline_dataset(db: Session, run_detection: bool = True) -> dict[str, Any]:
    """
    Generate deterministic simulated baseline dataset:
    - 120 financial accounts (mix of retail, merchant, dormant)
    - ~1,120 transactions across 14 days (normal + realistic embedded anomalies + mule cluster + connected scenario)
    - ~240 login events & trusted devices
    """
    clear_telemetry_tables(db)
    seed_default_users(db)

    rng = random.Random(20260412)
    base_now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    accounts: list[Account] = []
    devices: list[Device] = []
    acc_city_map: dict[str, tuple[str, float, float]] = {}

    # 120 simulated accounts: ACC-1001 .. ACC-1120
    for i in range(1, 121):
        acc_id = f"ACC-{1000 + i}"
        fname = FIRST_NAMES[(i * 3) % len(FIRST_NAMES)]
        lname = LAST_NAMES[(i * 5) % len(LAST_NAMES)]
        city, lat, lon = CITIES[i % len(CITIES)]
        acc_city_map[acc_id] = (city, lat, lon)

        if i in (10, 20, 30, 40, 50, 60, 70, 80):
            acc_type = "merchant"
            holder = f"{lname} Digital Mart #{i // 10}"
            avg_monthly = 85000.0
            avg_freq = 18.0
        elif i in (84, 92):
            acc_type = "savings"
            holder = f"{fname} {lname}"
            avg_monthly = 6000.0
            avg_freq = 2.0
        else:
            acc_type = "savings" if i % 4 != 0 else "current"
            holder = f"{fname} {lname}"
            avg_monthly = float(rng.choice([8000, 12000, 18000, 25000, 35000]))
            avg_freq = float(rng.randint(3, 8))

        status = "dormant" if i in (84, 92) else "active"
        acc = Account(
            id=acc_id,
            holder_name=holder,
            upi_id=f"{fname.lower()}.{lname.lower()}{i}@okfinshield",
            account_type=acc_type,
            home_location=city,
            home_lat=lat,
            home_lon=lon,
            avg_monthly_tx_amount=avg_monthly,
            avg_tx_frequency=avg_freq,
            usual_active_hours="08-22",
            status=status,
            is_simulated=True,
            created_at=base_now - timedelta(days=180 + i),
        )
        accounts.append(acc)

        dev_name, os_name, browser = DEVICES[i % len(DEVICES)]
        devices.append(
            Device(
                account_id=acc_id,
                device_fingerprint=f"FP-TRUST-{acc_id}",
                device_name=dev_name,
                os=os_name,
                browser=browser,
                is_trusted=True,
                first_seen=base_now - timedelta(days=90),
                last_seen=base_now - timedelta(hours=rng.randint(2, 48)),
                is_simulated=True,
            )
        )

    db.add_all(accounts)
    db.add_all(devices)
    db.flush()

    txs: list[Transaction] = []
    logins: list[LoginEvent] = []
    tx_seq = 10001
    log_seq = 5001

    # Normal baseline accounts: ACC-1001..ACC-1080 (excluding special scenario accounts 1024, 1042)
    normal_pool = [f"ACC-{1000 + i}" for i in range(1, 81) if (1000 + i) not in (1024, 1042)]
    merchant_pool = [f"ACC-{1000 + i}" for i in (10, 20, 30, 40, 50, 60, 70, 80)]

    # Generate ~1,040 normal transactions over 14 days
    # Each account keeps a small set of recurring beneficiaries so "new beneficiary" stays meaningful
    preferred_receivers: dict[str, list[str]] = {}
    for acc_id in normal_pool + ["ACC-1024", "ACC-1042"]:
        peers = rng.sample(normal_pool, 3) + rng.sample(merchant_pool, 2)
        preferred_receivers[acc_id] = [p for p in peers if p != acc_id]

    for day_offset in range(14, 0, -1):
        day_base = base_now - timedelta(days=day_offset)
        for acc_id in normal_pool:
            # 1 normal tx per day per active account (~78 * 13 ~ 1,014 txns)
            if rng.random() < 0.92:
                recv = rng.choice(preferred_receivers[acc_id])
                hr = rng.randint(9, 21)
                ts = day_base.replace(hour=hr, minute=rng.randint(0, 59), second=rng.randint(0, 59))
                amt = round(rng.uniform(350.0, 4200.0), 2)
                city, _, _ = acc_city_map[acc_id]
                txs.append(
                    Transaction(
                        id=f"TXN-{tx_seq}",
                        sender_account_id=acc_id,
                        receiver_account_id=recv,
                        amount=amt,
                        timestamp=ts,
                        tx_type="P2M" if recv in merchant_pool else "P2P",
                        status="completed",
                        channel="UPI",
                        location=city,
                        device_fingerprint=f"FP-TRUST-{acc_id}",
                        notes="Routine UPI payment (simulated)",
                        ground_truth_label="normal",
                        is_simulated=True,
                    )
                )
                tx_seq += 1

    # Also build clean 14-day normal history for ACC-1024 and ACC-1042 so their baseline is well established
    for special_acc in ("ACC-1024", "ACC-1042"):
        city, _, _ = acc_city_map[special_acc]
        for d in range(14, 1, -1):
            ts = (base_now - timedelta(days=d)).replace(hour=rng.randint(10, 19), minute=rng.randint(5, 50))
            txs.append(
                Transaction(
                    id=f"TXN-{tx_seq}",
                    sender_account_id=special_acc,
                    receiver_account_id=rng.choice(preferred_receivers[special_acc]),
                    amount=round(rng.uniform(450.0, 2200.0), 2),
                    timestamp=ts,
                    tx_type="P2P",
                    status="completed",
                    channel="UPI",
                    location=city,
                    device_fingerprint=f"FP-TRUST-{special_acc}",
                    notes="Regular baseline payment (simulated)",
                    ground_truth_label="normal",
                    is_simulated=True,
                )
            )
            tx_seq += 1

    # Generate ~210 normal logins across accounts (including ACC-1024, ACC-1042)
    for acc_id in normal_pool[:65] + ["ACC-1024", "ACC-1042"]:
        city, lat, lon = acc_city_map[acc_id]
        idx = int(acc_id.split("-")[1]) - 1000
        dev_name, _, browser = DEVICES[idx % len(DEVICES)]
        for k in range(3):
            ts = (base_now - timedelta(days=12 - k * 4)).replace(hour=10 + k * 3, minute=rng.randint(0, 50))
            logins.append(
                LoginEvent(
                    account_id=acc_id,
                    id=f"LOG-{log_seq}",
                    timestamp=ts,
                    device_fingerprint=f"FP-TRUST-{acc_id}",
                    device_name=dev_name,
                    browser=browser,
                    ip_address=f"103.24.{idx % 200}.{10 + k}",
                    approx_location=city,
                    latitude=lat,
                    longitude=lon,
                    login_status="success",
                    auth_method="biometric",
                    ground_truth_label="normal",
                    is_simulated=True,
                )
            )
            log_seq += 1

    # Embed 1 pre-loaded standalone UPI anomaly (ACC-1055) and 1 standalone ATO anomaly (ACC-1066)
    # plus the flagship Scenario C (ACC-1024) and Scenario B mule cluster (ACC-1081..ACC-1086)
    # so the initial dashboard is immediately rich and coherent!
    # 1) Standalone UPI Anomaly on ACC-1055 (no ATO, no mule)
    t_upi = base_now - timedelta(hours=18)
    for step in range(3):
        txs.append(
            Transaction(
                id=f"TXN-{tx_seq}",
                sender_account_id="ACC-1055",
                receiver_account_id=f"ACC-{1110 + step}",
                amount=24500.0 + step * 3500.0,
                timestamp=t_upi + timedelta(minutes=step * 9),
                tx_type="P2P",
                status="completed",
                channel="UPI",
                location="Chennai, IN",
                device_fingerprint="FP-TRUST-ACC-1055",
                notes="Rapid high-value late-night transfer to new beneficiary (simulated)",
                ground_truth_label="upi_fraud",
                is_simulated=True,
            )
        )
        tx_seq += 1

    # 2) Standalone ATO Anomaly on ACC-1066 (no flagged transaction)
    t_ato = base_now - timedelta(hours=11)
    for f_i in range(3):
        logins.append(
            LoginEvent(
                id=f"LOG-{log_seq}",
                account_id="ACC-1066",
                timestamp=t_ato + timedelta(minutes=f_i * 3),
                device_fingerprint="FP-UNKNOWN-LINUX-66",
                device_name="Unknown Android Emulator",
                browser="Firefox 121",
                ip_address="185.199.110.42",
                approx_location="Delhi, IN",
                latitude=28.6139,
                longitude=77.2090,
                login_status="failed",
                auth_method="password",
                ground_truth_label="account_takeover",
                is_simulated=True,
            )
        )
        log_seq += 1
    logins.append(
        LoginEvent(
            id=f"LOG-{log_seq}",
            account_id="ACC-1066",
            timestamp=t_ato + timedelta(minutes=11),
            device_fingerprint="FP-UNKNOWN-LINUX-66",
            device_name="Unknown Android Emulator",
            browser="Firefox 121",
            ip_address="185.199.110.42",
            approx_location="Delhi, IN",
            latitude=28.6139,
            longitude=77.2090,
            login_status="success",
            auth_method="otp",
            ground_truth_label="account_takeover",
            is_simulated=True,
        )
    )
    log_seq += 1

    # 3) Flagship Connected Cross-Module Incident on ACC-1024 -> ACC-1091..ACC-1095
    t_c = base_now - timedelta(hours=4)
    for f_i in range(3):
        logins.append(
            LoginEvent(
                id=f"LOG-{log_seq}",
                account_id="ACC-1024",
                timestamp=t_c + timedelta(minutes=f_i * 2),
                device_fingerprint="FP-ROGUE-X900",
                device_name="Redmi Note 13 (Unrecognized)",
                browser="Chrome Mobile 125",
                ip_address="45.118.62.19",
                approx_location="Delhi, IN",
                latitude=28.6139,
                longitude=77.2090,
                login_status="failed",
                auth_method="password",
                ground_truth_label="cross_module",
                scenario_tag="scenario_c",
                is_simulated=True,
            )
        )
        log_seq += 1
    logins.append(
        LoginEvent(
            id=f"LOG-{log_seq}",
            account_id="ACC-1024",
            timestamp=t_c + timedelta(minutes=8),
            device_fingerprint="FP-ROGUE-X900",
            device_name="Redmi Note 13 (Unrecognized)",
            browser="Chrome Mobile 125",
            ip_address="45.118.62.19",
            approx_location="Delhi, IN",
            latitude=28.6139,
            longitude=77.2090,
            login_status="success",
            auth_method="otp",
            ground_truth_label="cross_module",
            scenario_tag="scenario_c",
            is_simulated=True,
        )
    )
    log_seq += 1

    # High-value UPI transfers shortly after suspicious login on ACC-1024
    for burst_i in range(3):
        txs.append(
            Transaction(
                id=f"TXN-{tx_seq}",
                sender_account_id="ACC-1024",
                receiver_account_id="ACC-1091" if burst_i < 2 else "ACC-1092",
                amount=48500.0 if burst_i == 0 else 32000.0,
                timestamp=t_c + timedelta(minutes=16 + burst_i * 5),
                tx_type="P2P",
                status="completed",
                channel="UPI",
                location="Delhi, IN",
                device_fingerprint="FP-ROGUE-X900",
                notes="High-value post-login UPI transfer (simulated Scenario C)",
                ground_truth_label="cross_module",
                scenario_tag="scenario_c",
                is_simulated=True,
            )
        )
        tx_seq += 1

    # Rapid mule forwarding chain ACC-1091 -> ACC-1092 -> ACC-1093 -> ACC-1094 -> ACC-1095
    mule_hops_c = [
        ("ACC-1091", "ACC-1092", 78000.0, 28),
        ("ACC-1092", "ACC-1093", 74000.0, 41),
        ("ACC-1092", "ACC-1094", 31000.0, 46),
        ("ACC-1093", "ACC-1095", 71500.0, 58),
        ("ACC-1094", "ACC-1095", 29500.0, 64),
        ("ACC-1095", "ACC-1091", 25000.0, 79),
    ]
    for src, dst, amt, mins in mule_hops_c:
        txs.append(
            Transaction(
                id=f"TXN-{tx_seq}",
                sender_account_id=src,
                receiver_account_id=dst,
                amount=amt,
                timestamp=t_c + timedelta(minutes=mins),
                tx_type="TRANSFER",
                status="completed",
                channel="UPI",
                location="Delhi, IN",
                notes="Rapid multi-hop mule forwarding (simulated Scenario C)",
                ground_truth_label="mule",
                scenario_tag="scenario_c",
                is_simulated=True,
            )
        )
        tx_seq += 1

    db.add_all(txs)
    db.add_all(logins)
    db.commit()

    # Expand baseline deterministically to 200 accounts and 2,000 transactions so resets remain consistent
    exp_summary = expand_baseline_dataset(
        db,
        target_accounts=200,
        target_transactions=2000,
        run_detection=False,
    )

    summary: dict[str, Any] = {
        "accounts": len(accounts) + exp_summary.get("added_accounts", 0),
        "transactions": len(txs) + exp_summary.get("added_transactions", 0),
        "login_events": len(logins) + exp_summary.get("added_login_events", 0),
        "devices": len(devices) + exp_summary.get("added_devices", 0),
    }

    if run_detection:
        summary["detection"] = run_full_pipeline(db)

    return summary


SPECIAL_SCENARIO_ACCOUNTS = {
    "ACC-1024",
    "ACC-1042",
    "ACC-1055",
    "ACC-1066",
    "ACC-1081",
    "ACC-1082",
    "ACC-1083",
    "ACC-1084",
    "ACC-1085",
    "ACC-1086",
}


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def expand_baseline_dataset(
    db: Session,
    target_accounts: int = 200,
    target_transactions: int = 2000,
    run_detection: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Idempotently expand the existing database additively up to `target_accounts` and `target_transactions`.
    Never deletes, modifies, or clears any existing rows. Uses deterministic seed 20260413.
    """
    existing_accounts = db.query(Account).all()
    existing_txs = db.query(Transaction).all()
    existing_logins = db.query(LoginEvent).all()
    existing_devices = db.query(Device).all()

    cur_acc_count = len(existing_accounts)
    cur_tx_count = len(existing_txs)
    acc_to_add = max(0, target_accounts - cur_acc_count)
    tx_to_add = max(0, target_transactions - cur_tx_count)

    if acc_to_add == 0 and tx_to_add == 0:
        return {
            "dry_run": dry_run,
            "added_accounts": 0,
            "added_devices": 0,
            "added_transactions": 0,
            "added_login_events": 0,
            "total_accounts": cur_acc_count,
            "total_transactions": cur_tx_count,
            "message": "Targets already met; no rows added.",
        }

    rng = random.Random(20260413)

    # Determine timestamp window from existing transactions
    min_ts_raw = db.query(func.min(Transaction.timestamp)).scalar()
    max_ts_raw = db.query(func.max(Transaction.timestamp)).scalar()
    now_utc = datetime.now(timezone.utc)
    min_ts = _to_utc(min_ts_raw) if min_ts_raw else (now_utc - timedelta(days=14))
    max_ts = _to_utc(max_ts_raw) if max_ts_raw else now_utc
    if max_ts <= min_ts:
        max_ts = min_ts + timedelta(days=14)

    def _clamp_ts(candidate: datetime) -> datetime:
        c = _to_utc(candidate)
        if c < min_ts:
            return min_ts + timedelta(minutes=5)
        if c > max_ts:
            return max_ts - timedelta(minutes=5)
        return c

    existing_acc_ids = {a.id for a in existing_accounts}
    existing_upi_ids = {a.upi_id for a in existing_accounts}
    existing_tx_ids = {t.id for t in existing_txs}
    existing_log_ids = {l.id for l in existing_logins}
    existing_device_keys = {(d.account_id, d.device_fingerprint) for d in existing_devices}

    acc_nums = [
        int(a.id.split("-")[1]) for a in existing_accounts if "-" in a.id and a.id.split("-")[1].isdigit()
    ]
    next_acc_num = max(acc_nums) + 1 if acc_nums else 1121

    # 1. Plan new accounts (expected 80: ACC-1121 .. ACC-1200)
    new_accounts: list[Account] = []
    new_devices: list[Device] = []
    new_acc_city: dict[str, tuple[str, float, float]] = {}

    for k in range(acc_to_add):
        while f"ACC-{next_acc_num}" in existing_acc_ids:
            next_acc_num += 1
        acc_id = f"ACC-{next_acc_num}"
        existing_acc_ids.add(acc_id)
        num_for_upi = next_acc_num - 1000
        next_acc_num += 1

        fname = FIRST_NAMES[(k * 7 + 2) % len(FIRST_NAMES)]
        lname = LAST_NAMES[(k * 3 + 4) % len(LAST_NAMES)]
        city, lat, lon = CITIES[k % len(CITIES)]
        new_acc_city[acc_id] = (city, lat, lon)

        # Mix across 80 accounts: 6 merchants, 4 dormant, 12 current, 58 savings
        if k < 6:
            acc_type = "merchant"
            holder = f"{lname} Retail Hub #{k + 1}"
            avg_monthly = 85000.0
            avg_freq = 18.0
            status = "active"
        elif k < 10:
            acc_type = "savings"
            holder = f"{fname} {lname}"
            avg_monthly = 6000.0
            avg_freq = 2.0
            status = "dormant"
        elif k < 22:
            acc_type = "current"
            holder = f"{fname} {lname}"
            avg_monthly = float(rng.choice([12000, 18000, 25000, 35000]))
            avg_freq = float(rng.randint(3, 8))
            status = "active"
        else:
            acc_type = "savings"
            holder = f"{fname} {lname}"
            avg_monthly = float(rng.choice([8000, 12000, 18000, 25000, 35000]))
            avg_freq = float(rng.randint(3, 8))
            status = "active"

        upi_id = f"{fname.lower()}.{lname.lower()}{num_for_upi}@okfinshield"
        suffix = 1
        while upi_id in existing_upi_ids:
            upi_id = f"{fname.lower()}.{lname.lower()}{num_for_upi}_{suffix}@okfinshield"
            suffix += 1
        existing_upi_ids.add(upi_id)

        new_accounts.append(
            Account(
                id=acc_id,
                holder_name=holder,
                upi_id=upi_id,
                account_type=acc_type,
                home_location=city,
                home_lat=lat,
                home_lon=lon,
                avg_monthly_tx_amount=avg_monthly,
                avg_tx_frequency=avg_freq,
                usual_active_hours="08-22",
                status=status,
                is_simulated=True,
                created_at=min_ts - timedelta(days=120 + k),
            )
        )

        fp = f"FP-TRUST-{acc_id}"
        if (acc_id, fp) not in existing_device_keys:
            dev_name, os_name, browser = DEVICES[(k + 1) % len(DEVICES)]
            new_devices.append(
                Device(
                    account_id=acc_id,
                    device_fingerprint=fp,
                    device_name=dev_name,
                    os=os_name,
                    browser=browser,
                    is_trusted=True,
                    first_seen=min_ts - timedelta(days=60),
                    last_seen=max_ts - timedelta(hours=rng.randint(2, 36)),
                    is_simulated=True,
                )
            )
            existing_device_keys.add((acc_id, fp))

    # Build lookup pools combining existing + newly planned accounts
    all_accounts_pool = existing_accounts + new_accounts
    acc_map_all = {a.id: a for a in all_accounts_pool}
    old_normal_pool = [
        a.id
        for a in existing_accounts
        if a.id not in SPECIAL_SCENARIO_ACCOUNTS and a.account_type != "merchant" and a.status != "dormant"
    ]
    old_merchant_pool = [a.id for a in existing_accounts if a.account_type == "merchant"]
    new_merchant_pool = [a.id for a in new_accounts if a.account_type == "merchant"]
    all_merchants = old_merchant_pool + new_merchant_pool

    # Identify special roles among new accounts (or fallback safely if fewer than 80 added)
    new_active_non_merchants = [
        a.id for a in new_accounts if a.account_type != "merchant" and a.status != "dormant"
    ]
    if len(new_active_non_merchants) >= 25:
        upi_fraud_senders = new_active_non_merchants[0:5]  # 5 accounts
        cross_mod_accounts = new_active_non_merchants[5:7]  # 2 accounts
        ato_only_account = new_active_non_merchants[7]  # 1 account (3rd ATO account)
        mule2_victims = new_active_non_merchants[10:13]  # 3 victim accounts
        mule2_layers = new_active_non_merchants[13:15]  # 2 layering accounts
        mule2_cashouts = new_active_non_merchants[15:17]  # 2 cash-out accounts
        new_normal_pool = [
            aid
            for aid in new_active_non_merchants
            if aid not in set(mule2_victims + mule2_layers + mule2_cashouts)
        ]
    else:
        upi_fraud_senders = []
        cross_mod_accounts = []
        ato_only_account = None
        mule2_victims, mule2_layers, mule2_cashouts = [], [], []
        new_normal_pool = new_active_non_merchants

    new_txs: list[Transaction] = []
    new_logins: list[LoginEvent] = []
    tx_seq = 50001
    log_seq = 8001

    def _next_tx_id() -> str:
        nonlocal tx_seq
        while f"TXN-{tx_seq}" in existing_tx_ids:
            tx_seq += 1
        tid = f"TXN-{tx_seq}"
        existing_tx_ids.add(tid)
        tx_seq += 1
        return tid

    def _next_log_id() -> str:
        nonlocal log_seq
        while f"LOG-{log_seq}" in existing_log_ids:
            log_seq += 1
        lid = f"LOG-{log_seq}"
        existing_log_ids.add(lid)
        log_seq += 1
        return lid

    # 2. Plan special fraud-pattern transactions & ATO logins (only when we have tx headroom)
    planned_special_txs: list[Transaction] = []
    planned_baseline_for_special: list[Transaction] = []

    if tx_to_add >= 200 and upi_fraud_senders and mule2_layers:
        # Clean baseline (>= 8 normal txns) for UPI fraud senders and cross-module accounts
        special_senders_needing_baseline = upi_fraud_senders + cross_mod_accounts
        peer_candidates = [
            a for a in (new_normal_pool + old_normal_pool) if a not in special_senders_needing_baseline
        ]
        for s_id in special_senders_needing_baseline:
            s_acc = acc_map_all[s_id]
            s_peers = rng.sample([p for p in peer_candidates if p != s_id], min(3, len(peer_candidates)))
            s_merchs = rng.sample(all_merchants, min(2, len(all_merchants)))
            recvs = s_peers + s_merchs
            for d_idx in range(9):
                day_dt = min_ts + timedelta(
                    days=d_idx % 10, hours=rng.randint(10, 19), minutes=rng.randint(5, 50)
                )
                ts = _clamp_ts(day_dt.replace(hour=rng.randint(10, 19)))
                recv = recvs[d_idx % len(recvs)]
                planned_baseline_for_special.append(
                    Transaction(
                        id=_next_tx_id(),
                        sender_account_id=s_id,
                        receiver_account_id=recv,
                        amount=round(rng.uniform(450.0, 2600.0), 2),
                        timestamp=ts,
                        tx_type="P2M" if recv in all_merchants else "P2P",
                        status="completed",
                        channel="UPI",
                        location=s_acc.home_location,
                        device_fingerprint=f"FP-TRUST-{s_id}",
                        notes="Baseline payment prior to anomaly (simulated)",
                        ground_truth_label="normal",
                        is_simulated=True,
                    )
                )

        # A. ~40 Standalone UPI Fraud transactions across 5 senders (2 bursts x 4 rapid nocturnal txns each)
        unseen_pool = [
            a.id
            for a in new_accounts
            if a.id
            not in set(upi_fraud_senders + cross_mod_accounts + mule2_victims + mule2_layers + mule2_cashouts)
        ]
        for s_idx, s_id in enumerate(upi_fraud_senders):
            s_acc = acc_map_all[s_id]
            for burst_day in (11, 13):
                base_night = (min_ts + timedelta(days=burst_day)).replace(
                    hour=1 + (s_idx % 3), minute=10, second=0, microsecond=0
                )
                for step in range(4):
                    recv = unseen_pool[(s_idx * 8 + burst_day + step) % len(unseen_pool)]
                    if recv == s_id:
                        recv = unseen_pool[0]
                    ts = _clamp_ts(base_night + timedelta(minutes=step * 4))
                    planned_special_txs.append(
                        Transaction(
                            id=_next_tx_id(),
                            sender_account_id=s_id,
                            receiver_account_id=recv,
                            amount=round(rng.uniform(22000.0, 58000.0), 2),
                            timestamp=ts,
                            tx_type="P2P",
                            status="completed",
                            channel="UPI",
                            location=s_acc.home_location,
                            device_fingerprint=f"FP-TRUST-{s_id}",
                            notes="Expansion standalone UPI fraud burst (simulated)",
                            ground_truth_label="upi_fraud",
                            scenario_tag="upi_expansion",
                            is_simulated=True,
                        )
                    )

        # B. ~50 Mule Cluster #2 transactions (ground_truth_label="mule", scenario_tag="mule_cluster_2")
        v1, v2, v3 = mule2_victims
        l1, l2 = mule2_layers
        c1, c2 = mule2_cashouts
        for rnd in range(5):
            t0 = _clamp_ts(min_ts + timedelta(days=5 + rnd * 2, hours=14, minutes=0))
            in_amt1 = round(rng.uniform(18000.0, 32000.0), 2)
            in_amt2 = round(rng.uniform(16000.0, 29000.0), 2)
            in_amt3 = round(rng.uniform(15000.0, 26000.0), 2)
            hop_seq = [
                (v1, l1, in_amt1, 0),
                (v2, l1, in_amt2, 6),
                (v3, l2, in_amt3, 10),
                (l1, l2, round((in_amt1 + in_amt2) * 0.48, 2), 26),
                (l1, c1, round((in_amt1 + in_amt2) * 0.46, 2), 34),
                (l2, c1, round(in_amt3 * 0.50, 2), 45),
                (l2, c2, round(in_amt3 * 0.44, 2), 52),
                # Circular flows of length 3 and 4
                (c1, l1, round(in_amt1 * 0.65, 2), 68),
                (c2, l2, round(in_amt3 * 0.60, 2), 75),
                (l2, c2, round(in_amt3 * 0.55, 2), 84),
            ]
            for src, dst, amt, m in hop_seq:
                planned_special_txs.append(
                    Transaction(
                        id=_next_tx_id(),
                        sender_account_id=src,
                        receiver_account_id=dst,
                        amount=max(6000.0, amt),
                        timestamp=_clamp_ts(t0 + timedelta(minutes=m)),
                        tx_type="TRANSFER",
                        status="completed",
                        channel="UPI",
                        location=acc_map_all[src].home_location,
                        device_fingerprint=f"FP-TRUST-{src}",
                        notes="Expansion mule_cluster_2 layered forwarding (simulated)",
                        ground_truth_label="mule",
                        scenario_tag="mule_cluster_2",
                        is_simulated=True,
                    )
                )

        # C. ~16 Cross-module transactions + Suspicious ATO logins on 2 cross-module accounts + 1 ATO-only account
        ato_targets = cross_mod_accounts + ([ato_only_account] if ato_only_account else [])
        for a_idx, acc_id in enumerate(ato_targets):
            acc = acc_map_all[acc_id]
            # Pick a city different from home location for improbable travel
            alt_city, alt_lat, alt_lon = next(c for c in CITIES if c[0] != acc.home_location)
            t_ato = _clamp_ts(min_ts + timedelta(days=11 + a_idx, hours=1, minutes=20))
            rogue_fp = f"FP-ROGUE-EXP-{acc_id}"
            for f_i in range(3):
                new_logins.append(
                    LoginEvent(
                        id=_next_log_id(),
                        account_id=acc_id,
                        timestamp=_clamp_ts(t_ato + timedelta(minutes=f_i * 2)),
                        device_fingerprint=rogue_fp,
                        device_name="Unknown Linux Browser",
                        browser="Firefox 124",
                        ip_address=f"185.220.105.{20 + a_idx * 3 + f_i}",
                        approx_location=alt_city,
                        latitude=alt_lat,
                        longitude=alt_lon,
                        login_status="failed",
                        auth_method="password",
                        ground_truth_label=(
                            "cross_module" if acc_id in cross_mod_accounts else "account_takeover"
                        ),
                        scenario_tag=(
                            "cross_module_expansion" if acc_id in cross_mod_accounts else "ato_expansion"
                        ),
                        is_simulated=True,
                    )
                )
            new_logins.append(
                LoginEvent(
                    id=_next_log_id(),
                    account_id=acc_id,
                    timestamp=_clamp_ts(t_ato + timedelta(minutes=8)),
                    device_fingerprint=rogue_fp,
                    device_name="Unknown Linux Browser",
                    browser="Firefox 124",
                    ip_address=f"185.220.105.{20 + a_idx * 3}",
                    approx_location=alt_city,
                    latitude=alt_lat,
                    longitude=alt_lon,
                    login_status="success",
                    auth_method="otp",
                    ground_truth_label="cross_module" if acc_id in cross_mod_accounts else "account_takeover",
                    scenario_tag=(
                        "cross_module_expansion" if acc_id in cross_mod_accounts else "ato_expansion"
                    ),
                    is_simulated=True,
                )
            )

            # For the 2 cross-module accounts, initiate post-login high-value transfers into mule_cluster_2
            if acc_id in cross_mod_accounts:
                target_layer = l1 if a_idx == 0 else l2
                target_cash = c1 if a_idx == 0 else c2
                for step_i in range(4):
                    amt = round(rng.uniform(28000.0, 52000.0), 2)
                    planned_special_txs.append(
                        Transaction(
                            id=_next_tx_id(),
                            sender_account_id=acc_id,
                            receiver_account_id=target_layer if step_i < 3 else target_cash,
                            amount=amt,
                            timestamp=_clamp_ts(t_ato + timedelta(minutes=16 + step_i * 5)),
                            tx_type="P2P",
                            status="completed",
                            channel="UPI",
                            location=alt_city,
                            device_fingerprint=rogue_fp,
                            notes="Post-ATO high-value transfer into mule_cluster_2 (simulated)",
                            ground_truth_label="cross_module",
                            scenario_tag="cross_module_expansion",
                            is_simulated=True,
                        )
                    )
                # Follow-up forwarding legs from target_layer inside 35 min
                for hop_i in range(4):
                    planned_special_txs.append(
                        Transaction(
                            id=_next_tx_id(),
                            sender_account_id=target_layer,
                            receiver_account_id=(
                                target_cash if hop_i % 2 == 0 else (l2 if target_layer == l1 else l1)
                            ),
                            amount=round(rng.uniform(24000.0, 44000.0), 2),
                            timestamp=_clamp_ts(t_ato + timedelta(minutes=34 + hop_i * 7)),
                            tx_type="TRANSFER",
                            status="completed",
                            channel="UPI",
                            location=acc_map_all[target_layer].home_location,
                            device_fingerprint=f"FP-TRUST-{target_layer}",
                            notes="Downstream forwarding of post-ATO funds (simulated)",
                            ground_truth_label="cross_module",
                            scenario_tag="cross_module_expansion",
                            is_simulated=True,
                        )
                    )

    # Trim special lists only if tx_to_add was smaller than planned special count
    all_special_and_base = planned_baseline_for_special + planned_special_txs
    if len(all_special_and_base) > tx_to_add:
        all_special_and_base = all_special_and_base[:tx_to_add]
    new_txs.extend(all_special_and_base)

    # 3. Fill exact remaining transactions with normal traffic (connecting new & old accounts ~25%)
    remaining_normal_needed = max(0, tx_to_add - len(new_txs))
    if remaining_normal_needed > 0:
        sender_pool = new_normal_pool if new_normal_pool else old_normal_pool
        # Pre-assign 3 peers + 2 merchants per sender
        pref_new_recvs: dict[str, list[str]] = {}
        safe_peers = [a for a in (new_normal_pool + old_normal_pool) if a not in SPECIAL_SCENARIO_ACCOUNTS]
        for s_id in sender_pool + old_normal_pool:
            p_cand = [p for p in safe_peers if p != s_id]
            peers = rng.sample(p_cand, min(3, len(p_cand))) if p_cand else []
            merchs = rng.sample(all_merchants, min(2, len(all_merchants))) if all_merchants else []
            pref_new_recvs[s_id] = peers + merchs

        old_safe_pool = [a for a in old_normal_pool if a not in SPECIAL_SCENARIO_ACCOUNTS]
        new_safe_pool = [
            a for a in (new_normal_pool + new_merchant_pool) if a not in SPECIAL_SCENARIO_ACCOUNTS
        ]

        for idx in range(remaining_normal_needed):
            # Ensure ~25% cross between new and old accounts (both directions)
            roll = rng.random()
            if roll < 0.13 and sender_pool and old_safe_pool:
                s_id = sender_pool[idx % len(sender_pool)]
                r_id = old_safe_pool[(idx * 3) % len(old_safe_pool)]
            elif roll < 0.26 and old_safe_pool and new_safe_pool:
                s_id = old_safe_pool[idx % len(old_safe_pool)]
                r_id = new_safe_pool[(idx * 5) % len(new_safe_pool)]
            else:
                s_id = sender_pool[idx % len(sender_pool)]
                choices = [c for c in pref_new_recvs.get(s_id, []) if c != s_id]
                r_id = rng.choice(choices) if choices else old_safe_pool[0]

            if s_id == r_id:
                r_id = next(p for p in safe_peers if p != s_id)

            s_acc = acc_map_all[s_id]
            day_off = rng.randint(0, max(1, (max_ts - min_ts).days - 1))
            hr = rng.randint(9, 21)
            candidate_dt = (min_ts + timedelta(days=day_off)).replace(
                hour=hr, minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0
            )
            ts = _clamp_ts(candidate_dt)
            is_merch = acc_map_all[r_id].account_type == "merchant"
            use_alt_chan = rng.random() < 0.05
            channel = rng.choice(["IMPS", "NEFT"]) if use_alt_chan else "UPI"
            tx_type = "TRANSFER" if use_alt_chan else ("P2M" if is_merch else "P2P")
            amt = round(rng.uniform(350.0, 4200.0), 2)

            new_txs.append(
                Transaction(
                    id=_next_tx_id(),
                    sender_account_id=s_id,
                    receiver_account_id=r_id,
                    amount=amt,
                    timestamp=ts,
                    tx_type=tx_type,
                    status="completed",
                    channel=channel,
                    location=s_acc.home_location,
                    device_fingerprint=f"FP-TRUST-{s_id}",
                    notes="Expansion routine payment (simulated)",
                    ground_truth_label="normal",
                    is_simulated=True,
                )
            )

    # 4. Plan ~120 normal login events across new accounts
    if new_accounts:
        for idx, acc in enumerate(new_accounts[:60]):
            for k in range(2):
                ts = _clamp_ts(
                    min_ts
                    + timedelta(days=(idx + k * 5) % 13, hours=10 + (k * 4) % 9, minutes=rng.randint(0, 50))
                )
                dev_name, _, browser = DEVICES[(idx + 1) % len(DEVICES)]
                new_logins.append(
                    LoginEvent(
                        id=_next_log_id(),
                        account_id=acc.id,
                        timestamp=ts,
                        device_fingerprint=f"FP-TRUST-{acc.id}",
                        device_name=dev_name,
                        browser=browser,
                        ip_address=f"103.28.{(idx + 10) % 200}.{15 + k}",
                        approx_location=acc.home_location,
                        latitude=acc.home_lat,
                        longitude=acc.home_lon,
                        login_status="success",
                        auth_method="biometric",
                        ground_truth_label="normal",
                        is_simulated=True,
                    )
                )

    result_payload: dict[str, Any] = {
        "dry_run": dry_run,
        "added_accounts": len(new_accounts),
        "added_devices": len(new_devices),
        "added_transactions": len(new_txs),
        "added_login_events": len(new_logins),
        "total_accounts": cur_acc_count + len(new_accounts),
        "total_transactions": cur_tx_count + len(new_txs),
    }

    if dry_run:
        result_payload["sample_accounts"] = [
            {"id": a.id, "type": a.account_type, "status": a.status, "location": a.home_location}
            for a in new_accounts[:5]
        ]
        result_payload["sample_transactions"] = [
            {
                "id": t.id,
                "sender": t.sender_account_id,
                "receiver": t.receiver_account_id,
                "amount": t.amount,
                "label": t.ground_truth_label,
                "timestamp": t.timestamp.isoformat(),
            }
            for t in new_txs[:5]
        ]
        return result_payload

    try:
        if new_accounts:
            db.add_all(new_accounts)
            db.flush()
        if new_devices:
            db.add_all(new_devices)
        if new_txs:
            db.add_all(new_txs)
        if new_logins:
            db.add_all(new_logins)
        db.commit()
        invalidate_tx_stats_cache()
    except Exception:
        db.rollback()
        raise

    if run_detection:
        result_payload["detection"] = run_full_pipeline(db)

    return result_payload


def run_full_pipeline(db: Session) -> dict[str, Any]:
    """Execute all 3 detection modules and the Cross-Module Correlation Engine in sequence."""
    upi_res = run_upi_detection_all(db)
    mule_res = analyze_mule_network(db)
    ato_res = run_ato_detection_all(db)
    corr_res = run_cross_module_correlation(db, preserve_existing_notes=True)
    return {
        "upi_fraud": upi_res,
        "money_mule": {
            "nodes": mule_res["nodes"],
            "edges": mule_res["edges"],
            "clusters_detected": len(mule_res["clusters"]),
            "flagged_accounts": mule_res["flagged_accounts"],
        },
        "account_takeover": ato_res,
        "cross_module_correlation": {
            "total_investigations": corr_res["total_investigations"],
            "cross_module_incidents": corr_res["cross_module_incidents"],
        },
    }


def inject_demo_scenario(db: Session, scenario: str) -> dict[str, Any]:
    """Load one of the three predefined judge demo scenarios and run full detection."""
    if db.query(Account).count() == 0:
        seed_baseline_dataset(db, run_detection=False)

    now = datetime.now(timezone.utc)
    tx_count = db.query(Transaction).count()
    tx_seq = 20000 + tx_count + 1

    if scenario == "scenario_a":
        # Scenario A: Suspicious UPI Activity on ACC-1042
        late_ts = now.replace(hour=2, minute=10, second=0, microsecond=0)
        for idx, (recv, amt) in enumerate(
            [("ACC-1102", 29500.0), ("ACC-1103", 36000.0), ("ACC-1104", 42000.0)]
        ):
            db.add(
                Transaction(
                    id=f"TXN-{tx_seq + idx}",
                    sender_account_id="ACC-1042",
                    receiver_account_id=recv,
                    amount=amt,
                    timestamp=late_ts + timedelta(minutes=idx * 6),
                    tx_type="P2P",
                    status="completed",
                    channel="UPI",
                    location="Bengaluru, IN",
                    device_fingerprint="FP-TRUST-ACC-1042",
                    notes="Scenario A: Sudden high-value nocturnal burst to new recipients (simulated)",
                    ground_truth_label="upi_fraud",
                    scenario_tag="scenario_a",
                    is_simulated=True,
                )
            )
        db.commit()
        pipeline = run_full_pipeline(db)
        return {
            "scenario": "scenario_a",
            "title": "Scenario A: Suspicious UPI Activity (ACC-1042)",
            "description": "Low-volume account ACC-1042 initiated 3 rapid late-night high-value UPI transfers to unseen beneficiaries.",
            "pipeline": pipeline,
        }

    if scenario == "scenario_b":
        # Scenario B: Suspicious Money Mule Network (ACC-1081..ACC-1086)
        hops = [
            ("ACC-1071", "ACC-1081", 45000.0, 0),
            ("ACC-1072", "ACC-1081", 52000.0, 5),
            ("ACC-1073", "ACC-1081", 39000.0, 9),
            ("ACC-1081", "ACC-1082", 132000.0, 18),
            ("ACC-1082", "ACC-1083", 64000.0, 29),
            ("ACC-1082", "ACC-1084", 63000.0, 34),
            ("ACC-1083", "ACC-1085", 61000.0, 44),
            ("ACC-1084", "ACC-1085", 59500.0, 49),
            ("ACC-1085", "ACC-1081", 32000.0, 61),
        ]
        for idx, (src, dst, amt, m) in enumerate(hops):
            db.add(
                Transaction(
                    id=f"TXN-{tx_seq + idx}",
                    sender_account_id=src,
                    receiver_account_id=dst,
                    amount=amt,
                    timestamp=now - timedelta(minutes=90 - m),
                    tx_type="TRANSFER",
                    status="completed",
                    channel="UPI",
                    location="Hyderabad, IN",
                    notes="Scenario B: Fan-in collector -> rapid forwarding -> circular mule loop (simulated)",
                    ground_truth_label="mule",
                    scenario_tag="scenario_b",
                    is_simulated=True,
                )
            )
        db.commit()
        pipeline = run_full_pipeline(db)
        return {
            "scenario": "scenario_b",
            "title": "Scenario B: Suspicious Money Mule Network (ACC-1081..ACC-1085)",
            "description": "Multi-source aggregation into ACC-1081 rapidly forwarded through layered accounts ACC-1082..ACC-1085 with circular return.",
            "pipeline": pipeline,
        }

    # Scenario C: Reset and reload clean baseline + flagship ACC-1024 cross-module incident
    seed_baseline_dataset(db, run_detection=True)
    return {
        "scenario": "scenario_c",
        "title": "Scenario C: Connected Account Takeover, UPI Fraud & Mule Network (ACC-1024)",
        "description": "New unrecognized device & improbable location login on ACC-1024 -> high-value UPI transfer -> rapid mule network forwarding.",
        "pipeline": run_full_pipeline(db),
    }


def build_labeled_evaluation_dataset() -> list[dict[str, Any]]:
    """
    Construct an independent labeled synthetic benchmark dataset (2,500 records: 1,650 normal, 850 fraud
    before label noise) with realistic overlapping distributions, stealth fraud, legitimate high-spend
    outliers, and 2.5% label noise for Train (60%) / Validation (20%) / Test (20%) evaluation.
    """
    rng = random.Random(998877)
    records: list[dict[str, Any]] = []

    # 1,650 normal records (~88% typical, ~12% legitimate high-spend / late-night outliers)
    for idx in range(1650):
        if idx % 8 == 0:
            # Legitimate unusual activity (travel, rent, electronics, festive purchase)
            amt_ratio = rng.uniform(2.0, 4.2)
            amt_z = rng.uniform(1.6, 3.6)
            tx_1h = float(rng.choice([1, 2, 2, 3]))
            tx_24h = float(rng.randint(2, 6))
            new_ben = float(rng.choice([0, 1, 1]))
            unusual_hr = float(rng.choice([0, 0, 1]))
            recv_flagged = float(rng.choice([0, 0, 0, 0, 1]))
            recv_cnt = float(rng.randint(1, 10))
            shift_r = rng.uniform(1.8, 4.0)
        else:
            amt_ratio = rng.uniform(0.25, 2.5)
            amt_z = (amt_ratio - 1.0) * rng.uniform(0.5, 1.4) + rng.uniform(-0.3, 0.5)
            tx_1h = float(rng.choice([1, 1, 1, 2, 3]))
            tx_24h = float(rng.randint(1, 5))
            new_ben = float(rng.choice([0, 0, 0, 1]))
            unusual_hr = float(rng.choice([0, 0, 0, 0, 1]))
            recv_flagged = 0.0 if rng.random() > 0.04 else 1.0
            recv_cnt = float(rng.randint(2, 25))
            shift_r = rng.uniform(0.4, 2.4)

        label = 1 if rng.random() < 0.025 else 0
        records.append(
            {
                "label": label,
                "features": {
                    "amount_ratio": round(amt_ratio, 3),
                    "amount_zscore": round(amt_z, 3),
                    "tx_count_1h": tx_1h,
                    "tx_count_24h": tx_24h,
                    "is_new_beneficiary": new_ben,
                    "is_unusual_hour": unusual_hr,
                    "receiver_flagged_history": recv_flagged,
                    "receiver_tx_count": recv_cnt,
                    "behavioral_shift_ratio": round(shift_r, 3),
                },
            }
        )

    # 850 fraud records (~75% overt/moderate anomaly, ~25% stealth low-and-slow mimicking baseline)
    for idx in range(850):
        if idx % 4 == 0:
            # Stealth / mimicry fraud staying close to normal baselines
            amt_ratio = rng.uniform(1.4, 2.8)
            amt_z = rng.uniform(0.8, 2.3)
            tx_1h = float(rng.choice([1, 2, 2]))
            tx_24h = float(rng.randint(2, 4))
            new_ben = float(rng.choice([0, 1]))
            unusual_hr = float(rng.choice([0, 0, 1]))
            recv_flagged = float(rng.choice([0, 0, 1]))
            recv_cnt = float(rng.randint(1, 8))
            shift_r = rng.uniform(1.1, 2.7)
        else:
            amt_ratio = rng.uniform(1.6, 10.5)
            amt_z = rng.uniform(1.4, 6.8)
            tx_1h = float(rng.randint(2, 6))
            tx_24h = float(rng.randint(3, 11))
            new_ben = float(rng.choice([1, 1, 1, 0]))
            unusual_hr = float(rng.choice([1, 1, 0]))
            recv_flagged = float(rng.choice([0, 1, 1, 2]))
            recv_cnt = float(rng.randint(0, 5))
            shift_r = rng.uniform(2.0, 8.0)

        label = 0 if rng.random() < 0.025 else 1
        records.append(
            {
                "label": label,
                "features": {
                    "amount_ratio": round(amt_ratio, 3),
                    "amount_zscore": round(amt_z, 3),
                    "tx_count_1h": tx_1h,
                    "tx_count_24h": tx_24h,
                    "is_new_beneficiary": new_ben,
                    "is_unusual_hour": unusual_hr,
                    "receiver_flagged_history": recv_flagged,
                    "receiver_tx_count": recv_cnt,
                    "behavioral_shift_ratio": round(shift_r, 3),
                },
            }
        )

    rng.shuffle(records)
    return records
