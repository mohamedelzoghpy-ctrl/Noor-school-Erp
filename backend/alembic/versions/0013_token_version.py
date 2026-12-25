"""token_version on users for access-token revocation

Fresh databases already get the column from 0001_core (kept in sync so the
old-schema migration tests can keep seeding data through the API); this
migration adds it to databases created before the column existed.

Revision ID: 0013_token_version
Revises: 0012_payments
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0013_token_version"
down_revision = "0012_payments"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    columns = {col["name"] for col in sa.inspect(op.get_bind()).get_columns("users")}
    return "token_version" in columns


def upgrade() -> None:
    if _has_column():
        return
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    if _has_column():
        op.drop_column("users", "token_version")
