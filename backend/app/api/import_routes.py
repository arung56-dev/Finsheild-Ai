import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import User
from app.services.import_service import (
    import_accounts_csv,
    import_transactions_csv,
    run_import_detection_background,
)
from app.utils.security import record_audit_log, require_permission

router = APIRouter(prefix="/api/import", tags=["Bulk CSV Import"])


def _parse_mapping(raw_mapping: Optional[str]) -> dict[str, str] | None:
    if not raw_mapping or not raw_mapping.strip():
        return None
    try:
        parsed = json.loads(raw_mapping)
        if not isinstance(parsed, dict):
            raise ValueError("column_mapping must be a JSON object")
        return {str(k): str(v) for k, v in parsed.items()}
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid column_mapping JSON: {exc}") from exc


@router.post("/accounts")
def bulk_import_accounts(
    file: UploadFile = File(...),
    dry_run: bool = Query(default=False),
    data_source: str = Query(default="csv_import", max_length=64),
    column_mapping: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    mapping = _parse_mapping(column_mapping)
    res = import_accounts_csv(db, file.file, dry_run=dry_run, data_source=data_source, column_mapping=mapping)
    if not dry_run:
        record_audit_log(
            db,
            user=current_user,
            action="BULK_IMPORT_ACCOUNTS",
            resource_type="import",
            resource_id=data_source,
            details=f"Imported {res['imported_rows']} accounts ({res['error_count']} errors)",
        )
        db.commit()
    return res


@router.post("/transactions")
def bulk_import_transactions(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    dry_run: bool = Query(default=False),
    data_source: str = Query(default="csv_import", max_length=64),
    column_mapping: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analyze")),
):
    mapping = _parse_mapping(column_mapping)
    res = import_transactions_csv(
        db, file.file, dry_run=dry_run, data_source=data_source, column_mapping=mapping
    )
    if not dry_run and res["imported_rows"] > 0:
        record_audit_log(
            db,
            user=current_user,
            action="BULK_IMPORT_TRANSACTIONS",
            resource_type="import",
            resource_id=data_source,
            details=f"Imported {res['imported_rows']} txns, stubs={res['stubs_created']}, errors={res['error_count']}",
        )
        db.commit()
        background_tasks.add_task(run_import_detection_background)
    return res
