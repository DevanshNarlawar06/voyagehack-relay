"""chat apps: linked Discord and WhatsApp accounts, link codes and what was sent

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("chat_accounts", "chat_link_codes", "chat_deliveries", "chat_inbound")


def _id() -> "sa.Column[Any]":
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), primary_key=True)


def _at(name: str) -> "sa.Column[Any]":
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _user() -> "sa.Column[Any]":
    return sa.Column(
        "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "chat_accounts",
        _id(),
        sa.Column("app", sa.String(16), nullable=False),
        _user(),
        sa.Column("account_hash", sa.String(64), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_nudge_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pending", postgresql.JSONB(), nullable=True),
        _at("created_at"),
        _at("updated_at"),
        sa.UniqueConstraint("app", "user_id"),
        sa.UniqueConstraint("app", "account_hash"),
    )
    op.create_table(
        "chat_link_codes",
        _id(),
        sa.Column("app", sa.String(16), nullable=False),
        _user(),
        sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _at("created_at"),
        _at("updated_at"),
    )
    op.create_table(
        "chat_deliveries",
        _id(),
        sa.Column(
            "account_id",
            sa.UUID(),
            sa.ForeignKey("chat_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ref", sa.String(64), nullable=False),
        _at("created_at"),
        _at("updated_at"),
        sa.UniqueConstraint("account_id", "ref"),
    )
    op.create_table(
        "chat_inbound",
        _id(),
        sa.Column("message_hash", sa.String(64), nullable=False, unique=True),
        _at("created_at"),
    )
    for table in _TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO relay_app")


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
