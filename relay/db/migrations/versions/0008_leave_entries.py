"""leave entries: opening balances and leave taken

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def upgrade() -> None:
    op.create_table(
        "leave_entries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("employee_id", sa.UUID(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("entry", _enum("leave_entry_kind", "opening", "taken"), nullable=False),
        sa.Column("leave_type", _enum("leave_type", "earned", "casual", "sick"), nullable=False),
        sa.Column("days", sa.Numeric(5, 1), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("recorded_by", sa.String(200), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.String(200), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("days >= 0", name="ck_leave_entries_days"),
        sa.CheckConstraint("end_date >= start_date", name="ck_leave_entries_dates"),
    )
    op.create_index("ix_leave_entries_employee_id", "leave_entries", ["employee_id"])
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON leave_entries TO relay_app")
    op.execute("GRANT SELECT ON leave_entries TO relay_readonly_auditor")


def downgrade() -> None:
    op.drop_table("leave_entries")
