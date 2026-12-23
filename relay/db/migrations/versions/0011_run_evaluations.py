"""run evaluations: one stored result for every finished run

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "run_evaluations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "run_id",
            sa.UUID(),
            sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("verdict", _enum("evaluation_verdict", "pass", "needs_review"), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.Column("sampled", sa.Boolean(), nullable=False),
        sa.Column("evaluator_version", sa.Integer(), nullable=False),
        sa.Column("settings_version", sa.Integer(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "review_outcome",
            _enum("review_outcome", "no_problem", "problem_found"),
            nullable=True,
        ),
        sa.Column("reviewed_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("ix_run_evaluations_verdict", "run_evaluations", ["verdict"])
    op.create_index("ix_model_payloads_run", "model_payloads", ["run_id"])
    op.execute("GRANT SELECT, INSERT, UPDATE ON run_evaluations TO relay_app")
    op.execute("GRANT SELECT ON run_evaluations TO relay_readonly_auditor")


def downgrade() -> None:
    op.drop_index("ix_model_payloads_run", table_name="model_payloads")
    op.drop_table("run_evaluations")
