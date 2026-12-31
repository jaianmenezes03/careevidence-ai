"""The Cost Ledger: the approved budgets and one entry for each attempt of a model call (ADR-011).

Revision ID: 0010_cost_ledger
Revises: 0009_search_index
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_cost_ledger"
down_revision: str | None = "0009_search_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Approved by the owner on 2026-12-30: USD 15 for H5 and USD 25 for H6, in billionths of a dollar.
# The application cannot change a limit. A new one needs a migration, and so a review.
_BUDGETS = {"h5": 15_000_000_000, "h6": 25_000_000_000}
_CLOSING = "cost_nano, input_tokens, output_tokens, latency_ms, model, provider, failure, closed_at"


def upgrade() -> None:
    budget = op.create_table(
        "cost_budget",
        sa.Column("budget_id", sa.String(64), primary_key=True),
        sa.Column("limit_nano", sa.BigInteger, nullable=False),
        sa.Column("last_reserved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("limit_nano >= 0", name="ck_cost_budget_limit"),
    )
    op.create_table(
        "cost_entry",
        sa.Column("call_id", sa.String(64), primary_key=True),
        sa.Column("attempt", sa.Integer, primary_key=True),
        sa.Column(
            "budget_id", sa.String(64), sa.ForeignKey("cost_budget.budget_id"), nullable=False
        ),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("component", sa.String(16), nullable=False),
        sa.Column("route", sa.String(64), nullable=False),
        sa.Column("reserved_nano", sa.BigInteger, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cost_nano", sa.BigInteger, nullable=True),
        sa.Column("input_tokens", sa.BigInteger, nullable=True),
        sa.Column("output_tokens", sa.BigInteger, nullable=True),
        sa.Column("latency_ms", sa.BigInteger, nullable=True),
        sa.Column("model", sa.Text, nullable=True),
        sa.Column("provider", sa.Text, nullable=True),
        sa.Column("failure", sa.String(64), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempt >= 1", name="ck_cost_entry_attempt"),
        sa.CheckConstraint("reserved_nano >= 0 AND cost_nano >= 0", name="ck_cost_entry_amounts"),
    )
    op.create_index("ix_cost_entry_budget", "cost_entry", ["budget_id"])
    op.create_index("ix_cost_entry_run", "cost_entry", ["tenant_id", "run_id"])
    op.bulk_insert(
        budget, [{"budget_id": name, "limit_nano": limit} for name, limit in _BUDGETS.items()]
    )
    if op.get_bind().dialect.name == "postgresql":
        # No row-level security: a budget is shared by every tenant, and no row has patient data.
        op.execute("GRANT SELECT, UPDATE (last_reserved_at) ON cost_budget TO careevidence_app")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ({_CLOSING}) ON cost_entry TO careevidence_app")


def downgrade() -> None:
    """Remove the ledger with every recorded cost. Export it first."""
    op.drop_table("cost_entry")
    op.drop_table("cost_budget")
