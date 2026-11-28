"""Persist OCR metadata and private answer operations."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("ocr_pages", sa.JSON(), server_default="[]", nullable=False))
    op.create_table("operations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("tool", sa.String(24), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("owner_id", "request_id", name="uq_operation_request"))
    op.create_index("ix_operations_owner_id", "operations", ["owner_id"])
    op.create_index("ix_operations_message_id", "operations", ["message_id"])


def downgrade():
    op.drop_table("operations")
    op.drop_column("documents", "ocr_pages")
