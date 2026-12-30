"""Add database-backed authentication rate-limit buckets.

Revision ID: 20261225_rate_limit
Revises: 20261223_stored_files
"""

from alembic import op
import sqlalchemy as sa


revision = "20261225_rate_limit"
down_revision = "20261223_stored_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_buckets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scope", sa.String(100), nullable=False),
        sa.Column("identifier_hash", sa.String(64), nullable=False),
        sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "scope",
            "identifier_hash",
            "window_seconds",
            name="uq_rate_limit_bucket",
        ),
    )


def downgrade() -> None:
    op.drop_table("rate_limit_buckets")
