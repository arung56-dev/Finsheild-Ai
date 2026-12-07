"""cross_bank_visibility_and_alerts

Revision ID: e399e1fa545d
Revises: 9debd1f14159
Create Date: 2026-12-03 23:46:37.704038

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e399e1fa545d"
down_revision: Union[str, Sequence[str], None] = "9debd1f14159"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.add_column(sa.Column("bank_code", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("ifsc_prefix", sa.String(length=16), nullable=True))
        batch_op.add_column(
            sa.Column("visibility", sa.String(length=24), nullable=False, server_default="full")
        )
        batch_op.add_column(
            sa.Column("data_source", sa.String(length=64), nullable=False, server_default="simulated")
        )
        batch_op.create_index(op.f("ix_accounts_bank_code"), ["bank_code"], unique=False)
        batch_op.create_index(op.f("ix_accounts_visibility"), ["visibility"], unique=False)
        batch_op.create_check_constraint(
            "ck_acc_visibility_valid",
            "visibility IN ('full', 'partial', 'external_stub')",
        )

    with op.batch_alter_table("fraud_alerts") as batch_op:
        batch_op.add_column(sa.Column("assigned_to_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(op.f("ix_fraud_alerts_assigned_to_id"), ["assigned_to_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_fraud_alerts_assigned_to_id",
            "users",
            ["assigned_to_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.add_column(
        "transactions",
        sa.Column("data_source", sa.String(length=64), nullable=False, server_default="simulated"),
    )


def downgrade() -> None:
    op.drop_column("transactions", "data_source")
    with op.batch_alter_table("fraud_alerts") as batch_op:
        batch_op.drop_constraint("fk_fraud_alerts_assigned_to_id", type_="foreignkey")
        batch_op.drop_index(op.f("ix_fraud_alerts_assigned_to_id"))
        batch_op.drop_column("sla_due_at")
        batch_op.drop_column("assigned_to_id")

    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_constraint("ck_acc_visibility_valid", type_="check")
        batch_op.drop_index(op.f("ix_accounts_visibility"))
        batch_op.drop_index(op.f("ix_accounts_bank_code"))
        batch_op.drop_column("data_source")
        batch_op.drop_column("visibility")
        batch_op.drop_column("ifsc_prefix")
        batch_op.drop_column("bank_code")
