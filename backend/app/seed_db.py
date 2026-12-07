"""Standalone database seeding & expansion CLI for FinShield AI (`python -m app.seed_db`)."""

import argparse
import json

from app.database import SessionLocal, check_database_connection, ensure_tables_initialized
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
from app.services.synthetic_data import (
    expand_baseline_dataset,
    seed_baseline_dataset,
    seed_default_users,
)


def _snapshot_counts(db, dialect: str) -> dict:
    return {
        "dialect": dialect,
        "roles": db.query(Role).count(),
        "users": db.query(User).count(),
        "accounts": db.query(Account).count(),
        "devices": db.query(Device).count(),
        "transactions": db.query(Transaction).count(),
        "login_events": db.query(LoginEvent).count(),
        "account_relationships": db.query(AccountRelationship).count(),
        "mule_clusters": db.query(MuleCluster).count(),
        "fraud_alerts": db.query(FraudAlert).count(),
        "investigations": db.query(Investigation).count(),
        "investigation_evidence": db.query(InvestigationEvidence).count(),
        "investigator_notes": db.query(InvestigatorNote).count(),
    }


def seed_database(
    force_reset: bool = False,
    expand: bool = False,
    target_accounts: int = 200,
    target_transactions: int = 2000,
    dry_run: bool = False,
) -> dict:
    db_ok, info = check_database_connection()
    if not db_ok:
        raise RuntimeError(f"Database connection failed: {info}")

    ensure_tables_initialized()
    db = SessionLocal()
    try:
        seed_default_users(db)
        if expand:
            exp_res = expand_baseline_dataset(
                db,
                target_accounts=target_accounts,
                target_transactions=target_transactions,
                run_detection=not dry_run,
                dry_run=dry_run,
            )
            return {
                "mode": "expand_dry_run" if dry_run else "expand",
                "expansion": exp_res,
                "totals": _snapshot_counts(db, info),
            }

        existing_accounts = db.query(Account).count()
        if force_reset or existing_accounts == 0:
            seed_baseline_dataset(db, run_detection=True)

        return _snapshot_counts(db, info)
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Seed or expand FinShield AI database with synthetic telemetry."
    )
    parser.add_argument(
        "--force-reset", action="store_true", help="Reset and re-seed all synthetic telemetry tables."
    )
    parser.add_argument(
        "--expand", action="store_true", help="Additively expand existing database up to target counts."
    )
    parser.add_argument(
        "--target-accounts", type=int, default=200, help="Target total account count for --expand."
    )
    parser.add_argument(
        "--target-transactions", type=int, default=2000, help="Target total transaction count for --expand."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview expansion counts and sample rows without writing."
    )
    args = parser.parse_args()
    summary = seed_database(
        force_reset=args.force_reset,
        expand=args.expand,
        target_accounts=args.target_accounts,
        target_transactions=args.target_transactions,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2))
