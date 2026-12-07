import csv
import io
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session
from ulid import ULID

from app.database import SessionLocal
from app.models.entities import Account, Transaction
from app.services.account_stub import parse_bank_from_identifier, resolve_or_create_account_stub
from app.services.fraud_correlation import run_cross_module_correlation
from app.services.mule_network_detection import analyze_mule_network
from app.services.transaction_detection import run_upi_detection_all

MAX_CSV_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_CSV_ROWS = 100_000


def _apply_mapping(row: dict[str, Any], mapping: dict[str, str] | None) -> dict[str, Any]:
    if not mapping:
        return {str(k).strip(): v for k, v in row.items() if k is not None}
    mapped: dict[str, Any] = {}
    for target_col, csv_col in mapping.items():
        if csv_col in row:
            mapped[target_col] = row[csv_col]
    # Keep unmapped standard columns too
    for k, v in row.items():
        if k is not None and k.strip() not in mapped:
            mapped[k.strip()] = v
    return mapped


def _parse_timestamp(raw: Any) -> datetime:
    if not raw or not str(raw).strip():
        return datetime.now(timezone.utc)
    val = str(raw).strip()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def run_import_detection_background() -> None:
    """Background task triggered after CSV commit to score newly imported data."""
    db = SessionLocal()
    try:
        run_upi_detection_all(db)
        analyze_mule_network(db)
        run_cross_module_correlation(db, preserve_existing_notes=True)
    finally:
        db.close()


def _stream_csv_rows(file_obj, max_bytes: int = MAX_CSV_BYTES):
    """Stream-read uploaded file enforcing the 10 MB byte limit."""
    file_obj.seek(0)
    raw = file_obj.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="CSV file exceeds maximum size of 10 MB")
    try:
        text_stream = io.StringIO(raw.decode("utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="File must be valid UTF-8 CSV") from exc
    reader = csv.DictReader(text_stream)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is missing a header row")
    return reader


def import_accounts_csv(
    db: Session,
    file_obj,
    dry_run: bool = True,
    data_source: str = "csv_import",
    column_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    reader = _stream_csv_rows(file_obj)
    errors: list[dict[str, Any]] = []
    preview: list[dict[str, Any]] = []
    to_insert: list[Account] = []
    seen_ids = {a.id for a in db.query(Account.id).all()}
    seen_upis = {a.upi_id for a in db.query(Account.upi_id).all()}
    total_rows = 0

    for idx, raw_row in enumerate(reader, start=1):
        total_rows = idx
        if idx > MAX_CSV_ROWS:
            raise HTTPException(status_code=400, detail=f"CSV exceeds maximum limit of {MAX_CSV_ROWS:,} rows")
        row = _apply_mapping(raw_row, column_mapping)
        acc_id = str(row.get("id") or row.get("account_id") or "").strip()
        upi_id = str(row.get("upi_id") or "").strip()
        holder_name = str(row.get("holder_name") or "Imported Account").strip()
        acc_type = str(row.get("account_type") or "savings").strip().lower()
        visibility = str(row.get("visibility") or "full").strip().lower()
        ifsc = str(row.get("ifsc_prefix") or "").strip() or None
        bank_code, clean_ifsc = parse_bank_from_identifier(upi_id or acc_id, row.get("bank_code"), ifsc)

        if not acc_id or len(acc_id) > 32:
            errors.append(
                {"row_number": idx, "error": "Missing or invalid account id (1-32 chars)", "raw": row}
            )
            continue
        if acc_id in seen_ids:
            errors.append({"row_number": idx, "error": f"Duplicate account id '{acc_id}'", "raw": row})
            continue
        if not upi_id:
            upi_id = f"{acc_id.lower()}@{bank_code.lower() if bank_code else 'imported'}"
        if upi_id in seen_upis:
            errors.append({"row_number": idx, "error": f"Duplicate upi_id '{upi_id}'", "raw": row})
            continue
        if acc_type not in ("savings", "current", "merchant"):
            errors.append({"row_number": idx, "error": f"Invalid account_type '{acc_type}'", "raw": row})
            continue
        if visibility not in ("full", "partial", "external_stub"):
            errors.append({"row_number": idx, "error": f"Invalid visibility '{visibility}'", "raw": row})
            continue

        try:
            avg_amt = float(row.get("avg_monthly_tx_amount") or 10000.0)
            avg_freq = float(row.get("avg_tx_frequency") or 4.0)
            if avg_amt < 0 or avg_freq < 0:
                raise ValueError("Negative baseline")
        except (ValueError, TypeError):
            errors.append({"row_number": idx, "error": "Invalid numeric baseline field", "raw": row})
            continue

        seen_ids.add(acc_id)
        seen_upis.add(upi_id)
        acc = Account(
            id=acc_id,
            holder_name=holder_name[:120],
            upi_id=upi_id[:120],
            account_type=acc_type,
            home_location=str(row.get("home_location") or "Mumbai, IN")[:120],
            avg_monthly_tx_amount=avg_amt,
            avg_tx_frequency=avg_freq,
            status=str(row.get("status") or "active")[:32],
            bank_code=bank_code,
            ifsc_prefix=clean_ifsc,
            visibility=visibility,
            data_source=data_source[:64],
            is_simulated=False,
        )
        to_insert.append(acc)
        if len(preview) < 20:
            preview.append(
                {
                    "id": acc.id,
                    "holder_name": acc.holder_name,
                    "upi_id": acc.upi_id,
                    "account_type": acc.account_type,
                    "visibility": acc.visibility,
                    "bank_code": acc.bank_code,
                }
            )

    imported = 0
    if not dry_run and to_insert:
        db.add_all(to_insert)
        db.commit()
        imported = len(to_insert)

    return {
        "dry_run": dry_run,
        "dataset": "accounts",
        "data_source": data_source,
        "total_rows": total_rows,
        "valid_rows": len(to_insert),
        "imported_rows": imported,
        "error_count": len(errors),
        "errors": errors[:200],
        "preview": preview,
    }


def import_transactions_csv(
    db: Session,
    file_obj,
    dry_run: bool = True,
    data_source: str = "csv_import",
    column_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    reader = _stream_csv_rows(file_obj)
    errors: list[dict[str, Any]] = []
    preview: list[dict[str, Any]] = []
    valid_records: list[dict[str, Any]] = []
    total_rows = 0

    for idx, raw_row in enumerate(reader, start=1):
        total_rows = idx
        if idx > MAX_CSV_ROWS:
            raise HTTPException(status_code=400, detail=f"CSV exceeds maximum limit of {MAX_CSV_ROWS:,} rows")
        row = _apply_mapping(raw_row, column_mapping)
        sender_raw = str(row.get("sender_account_id") or row.get("sender") or "").strip()
        recv_raw = str(row.get("receiver_account_id") or row.get("receiver") or "").strip()
        tx_type = str(row.get("tx_type") or "P2P").strip().upper()
        channel = str(row.get("channel") or "UPI").strip().upper()
        location = str(row.get("location") or "Unknown").strip()[:120]

        if not sender_raw or not recv_raw:
            errors.append(
                {"row_number": idx, "error": "Missing sender_account_id or receiver_account_id", "raw": row}
            )
            continue
        if sender_raw.lower() == recv_raw.lower():
            errors.append({"row_number": idx, "error": "Sender and receiver must be distinct", "raw": row})
            continue
        try:
            amt = float(row.get("amount") or 0)
            if amt <= 0 or amt > 10_000_000:
                raise ValueError("Amount out of bounds (0 < amount <= 10,000,000)")
        except (ValueError, TypeError):
            errors.append(
                {"row_number": idx, "error": "Invalid amount (must be > 0 and <= 10,000,000)", "raw": row}
            )
            continue
        if tx_type not in ("P2P", "P2M", "TRANSFER"):
            errors.append({"row_number": idx, "error": f"Invalid tx_type '{tx_type}'", "raw": row})
            continue
        if channel not in ("UPI", "IMPS", "NEFT"):
            errors.append({"row_number": idx, "error": f"Invalid channel '{channel}'", "raw": row})
            continue
        try:
            ts = _parse_timestamp(row.get("timestamp"))
        except (ValueError, TypeError):
            errors.append({"row_number": idx, "error": "Invalid ISO timestamp format", "raw": row})
            continue

        rec = {
            "id": str(row.get("id") or f"TXN-{ULID()}").strip()[:40],
            "sender_raw": sender_raw,
            "recv_raw": recv_raw,
            "amount": round(amt, 2),
            "tx_type": tx_type,
            "channel": channel,
            "location": location,
            "timestamp": ts,
            "bank_code": str(row.get("bank_code") or "").strip() or None,
            "ifsc_prefix": str(row.get("ifsc_prefix") or "").strip() or None,
            "notes": str(row.get("notes") or f"Imported from {data_source}")[:256],
        }
        valid_records.append(rec)
        if len(preview) < 20:
            preview.append(
                {
                    "id": rec["id"],
                    "sender": sender_raw,
                    "receiver": recv_raw,
                    "amount": rec["amount"],
                    "tx_type": tx_type,
                    "channel": channel,
                    "timestamp": ts.isoformat(),
                }
            )

    imported = 0
    stubs_created = 0
    if not dry_run and valid_records:
        existing_tx_ids = {t.id for t in db.query(Transaction.id).all()}
        tx_objs: list[Transaction] = []
        for rec in valid_records:
            s_acc, s_stub = resolve_or_create_account_stub(
                db, rec["sender_raw"], data_source=data_source, is_simulated=False
            )
            r_acc, r_stub = resolve_or_create_account_stub(
                db,
                rec["recv_raw"],
                bank_code=rec["bank_code"],
                ifsc_prefix=rec["ifsc_prefix"],
                data_source=data_source,
                is_simulated=False,
            )
            if s_stub:
                stubs_created += 1
            if r_stub:
                stubs_created += 1
            tid = rec["id"]
            if tid in existing_tx_ids:
                tid = f"TXN-{ULID()}"
            existing_tx_ids.add(tid)
            tx_objs.append(
                Transaction(
                    id=tid,
                    sender_account_id=s_acc.id,
                    receiver_account_id=r_acc.id,
                    amount=rec["amount"],
                    timestamp=rec["timestamp"],
                    tx_type=rec["tx_type"],
                    channel=rec["channel"],
                    location=rec["location"],
                    notes=rec["notes"],
                    data_source=data_source[:64],
                    is_simulated=False,
                )
            )
        db.add_all(tx_objs)
        db.commit()
        from app.utils.stats_cache import invalidate_tx_stats_cache

        invalidate_tx_stats_cache()
        imported = len(tx_objs)

    return {
        "dry_run": dry_run,
        "dataset": "transactions",
        "data_source": data_source,
        "total_rows": total_rows,
        "valid_rows": len(valid_records),
        "imported_rows": imported,
        "stubs_created": stubs_created,
        "error_count": len(errors),
        "errors": errors[:200],
        "preview": preview,
    }
