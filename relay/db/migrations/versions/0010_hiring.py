"""hiring: open jobs and the applications to them

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list["sa.Column[Any]"]:
    now = sa.func.now()
    return [
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "jobs",
        *_base(),
        sa.Column("ref", sa.String(32), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("department", sa.String(100), nullable=False),
        sa.Column("location", sa.String(100), nullable=False),
        sa.Column("manager_user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requirements", postgresql.JSONB(), nullable=False),
        sa.Column("open", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(200), nullable=False),
    )
    op.create_table(
        "applications",
        *_base(),
        sa.Column("ref", sa.String(32), nullable=False, unique=True),
        sa.Column("job_id", sa.UUID(), sa.ForeignKey("jobs.id"), nullable=False, index=True),
        sa.Column("person_id", sa.UUID(), sa.ForeignKey("persons.id"), nullable=False),
        sa.Column("resume_text", sa.Text(), nullable=True),  # encrypted; empty once deleted
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("evaluation", sa.Text(), nullable=True),  # encrypted JSON
        sa.Column("hire_ref", sa.String(64), nullable=True, unique=True),
        sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_applications_score"),
    )
    for table in ("jobs", "applications"):
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO relay_app")
        op.execute(f"GRANT SELECT ON {table} TO relay_readonly_auditor")


def downgrade() -> None:
    op.drop_table("applications")
    op.drop_table("jobs")
