import hashlib
import re

from sqlalchemy.orm import Session

from app.models.entities import Account

UPI_BANK_HANDLE_MAP = {
    "okicici": "ICICI",
    "icici": "ICICI",
    "okhdfcbank": "HDFC",
    "hdfcbank": "HDFC",
    "oksbi": "SBI",
    "sbi": "SBI",
    "okaxis": "AXIS",
    "axl": "AXIS",
    "axisbank": "AXIS",
    "ybl": "YESB",
    "ibl": "ICICI",
    "paytm": "PYTM",
    "ptyes": "YESB",
    "okfinshield": "FINSHIELD",
}


def parse_bank_from_identifier(
    identifier: str,
    explicit_bank: str | None = None,
    ifsc_prefix: str | None = None,
) -> tuple[str | None, str | None]:
    """Infer bank_code and normalized IFSC prefix from UPI handle or IFSC code."""
    clean_ifsc = ifsc_prefix.strip().upper()[:16] if ifsc_prefix else None
    if explicit_bank and explicit_bank.strip():
        return explicit_bank.strip().upper()[:32], clean_ifsc

    if "@" in identifier:
        handle = identifier.split("@", 1)[1].strip().lower()
        if handle in UPI_BANK_HANDLE_MAP:
            return UPI_BANK_HANDLE_MAP[handle], clean_ifsc
        cleaned = re.sub(r"[^a-z0-9]", "", handle).upper()[:16]
        return (cleaned or "EXTERNAL"), clean_ifsc

    if clean_ifsc and len(clean_ifsc) >= 4:
        return clean_ifsc[:4], clean_ifsc

    return "EXTERNAL", clean_ifsc


def resolve_or_create_account_stub(
    db: Session,
    identifier: str,
    bank_code: str | None = None,
    ifsc_prefix: str | None = None,
    data_source: str = "api_ingest",
    is_simulated: bool = False,
) -> tuple[Account, bool]:
    """
    Look up account by `id` or `upi_id`. If absent, create an `external_stub` account
    with neutral baselines and inferred bank metadata instead of failing with 404.
    """
    ident = identifier.strip()
    existing = db.query(Account).filter((Account.id == ident) | (Account.upi_id == ident)).first()
    if existing:
        return existing, False

    inferred_bank, clean_ifsc = parse_bank_from_identifier(ident, bank_code, ifsc_prefix)

    # Choose a safe PK <= 32 chars
    if "@" not in ident and len(ident) <= 32 and re.match(r"^[A-Za-z0-9_-]+$", ident):
        acc_id = ident
    else:
        digest = hashlib.sha1(ident.lower().encode("utf-8")).hexdigest()[:12].upper()
        acc_id = f"EXT-{digest}"
        # Guard extremely rare collision
        existing_id = db.query(Account).filter(Account.id == acc_id).first()
        if existing_id:
            acc_id = f"EXT-{hashlib.sha256(ident.encode('utf-8')).hexdigest()[:12].upper()}"

    upi_val = ident if "@" in ident else f"{ident.lower()}@external"
    if db.query(Account).filter(Account.upi_id == upi_val).first():
        upi_val = f"{acc_id.lower()}@external"

    stub = Account(
        id=acc_id,
        holder_name="Unknown",
        upi_id=upi_val[:120],
        account_type="savings",
        home_location="External Institution",
        home_lat=20.5937,
        home_lon=78.9629,
        avg_monthly_tx_amount=10000.0,
        avg_tx_frequency=4.0,
        usual_active_hours="00-23",
        status="active",
        bank_code=inferred_bank,
        ifsc_prefix=clean_ifsc,
        visibility="external_stub",
        data_source=data_source[:64],
        risk_score=0.0,
        risk_level="Low",
        is_simulated=is_simulated,
    )
    db.add(stub)
    db.flush()
    return stub, True
