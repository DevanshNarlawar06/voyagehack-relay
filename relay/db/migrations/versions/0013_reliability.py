"""reliability: one run per business event, employments, event receipts, verified outcomes

Adds columns and one table; removes nothing. Existing runs are linked to their employee and given
their business key where the match is certain. If an old duplicate exists, only the first live
run gets the key and the others keep none, so nothing is stopped or deleted.

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LINK_EMPLOYEE = """
UPDATE workflow_runs r SET employee_id = e.id FROM employees e
WHERE r.employee_id IS NULL AND (
    e.id::text = COALESCE(
        r.context #>> '{ctx,employee,employee_id}',
        r.context #>> '{ctx,leaver,employee_id}',
        r.context #>> '{ctx,employee_id}'
    )
    OR (r.definition_name = 'exit' AND e.employee_code = r.context #>> '{trigger,employee_code}')
)
"""
# An employee belongs to the offer onboarding used. Two offers for one record: leave it unlinked.
_LINK_OFFER = """
UPDATE employees e SET offer_id = o.offer_id FROM (
    SELECT r.employee_id, min(c.offer_id::text)::uuid AS offer_id
    FROM workflow_runs r JOIN candidates c ON c.external_ref = r.context #>> '{trigger,candidate_ref}'
    WHERE r.definition_name = 'onboarding' AND r.employee_id IS NOT NULL
      AND c.offer_id IS NOT NULL
    GROUP BY r.employee_id HAVING count(DISTINCT c.offer_id) = 1
) o WHERE e.id = o.employee_id
"""
_KEYS = """
UPDATE workflow_runs r SET business_key = k.key FROM (
    SELECT id, key, row_number() OVER (PARTITION BY name, key ORDER BY started_at, id) AS n FROM (
        SELECT id, definition_name AS name, started_at, CASE definition_name
            WHEN 'onboarding' THEN context #>> '{trigger,candidate_ref}'
            WHEN 'exit' THEN context #>> '{trigger,employee_code}'
            WHEN 'hiring' THEN context #>> '{trigger,application_ref}'
            WHEN 'data_request' THEN context #>> '{trigger,data_request_id}'
            WHEN 'onboarding_probation' THEN (context #>> '{ctx,employee_id}') || ':'
                || (context #>> '{ctx,probation_end}')
        END AS key
        FROM workflow_runs WHERE status NOT IN ('failed', 'cancelled')
    ) named WHERE key IS NOT NULL
) k WHERE r.id = k.id AND k.n = 1
"""


def upgrade() -> None:
    op.add_column("employees", sa.Column("offer_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_employees_offer", "employees", "offers", ["offer_id"], ["id"])
    op.create_unique_constraint("uq_employees_offer_id", "employees", ["offer_id"])
    op.add_column("employees", sa.Column("probation_confirmed_on", sa.Date(), nullable=True))
    op.add_column("data_requests", sa.Column("field", sa.String(32), nullable=True))
    op.add_column("data_requests", sa.Column("new_value", sa.Text(), nullable=True))
    op.add_column("data_requests", sa.Column("result", postgresql.JSONB(), nullable=True))
    op.add_column(
        "step_runs", sa.Column("round", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("run_evaluations", sa.Column("outcome", sa.String(32), nullable=True))
    op.add_column("workflow_runs", sa.Column("business_key", sa.String(200), nullable=True))
    op.add_column("workflow_runs", sa.Column("employee_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_workflow_runs_employee", "workflow_runs", "employees", ["employee_id"], ["id"]
    )
    op.create_index("ix_workflow_runs_employee", "workflow_runs", ["employee_id"])
    op.create_table(
        "event_receipts",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("event", sa.String(100), nullable=False),
        sa.Column("event_id", sa.String(200), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("run_ids", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("event", "event_id"),
    )  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON event_receipts TO relay_app")
    for statement in (_LINK_EMPLOYEE, _LINK_OFFER, _KEYS):
        op.execute(statement)
    op.create_index(
        "uq_workflow_runs_business_key",
        "workflow_runs",
        ["definition_name", "business_key"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('failed', 'cancelled')"),
    )


def downgrade() -> None:
    op.drop_table("event_receipts")
    op.drop_index("uq_workflow_runs_business_key", table_name="workflow_runs")
    op.drop_index("ix_workflow_runs_employee", table_name="workflow_runs")
    op.drop_constraint("fk_workflow_runs_employee", "workflow_runs", type_="foreignkey")
    op.drop_column("workflow_runs", "employee_id")
    op.drop_column("workflow_runs", "business_key")
    op.drop_column("run_evaluations", "outcome")
    op.drop_column("step_runs", "round")
    for column in ("result", "new_value", "field"):
        op.drop_column("data_requests", column)
    op.drop_constraint("uq_employees_offer_id", "employees", type_="unique")
    op.drop_constraint("fk_employees_offer", "employees", type_="foreignkey")
    op.drop_column("employees", "probation_confirmed_on")
    op.drop_column("employees", "offer_id")
