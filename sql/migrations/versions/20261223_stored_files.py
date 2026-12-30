"""Add private stored-file metadata.

Revision ID: 20261223_stored_files
Revises: 20261223_initial
"""

from alembic import op
import sqlalchemy as sa

revision = "20261223_stored_files"
down_revision = "20261223_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("object_key", sa.String(512), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("media_category", sa.String(20), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime()),
        sa.Column("deleted", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("object_key", name="uq_stored_files_object_key"),
    )
    op.create_index("ix_stored_files_owner_user_id", "stored_files", ["owner_user_id"])


def downgrade() -> None:
    op.drop_table("stored_files")
