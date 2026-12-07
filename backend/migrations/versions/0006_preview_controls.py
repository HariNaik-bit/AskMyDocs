"""Add isolated preview upload leases and shared usage windows."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "preview_uploads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("staging_id", sa.Uuid(), unique=True, nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_token", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_preview_uploads_owner_id", "preview_uploads", ["owner_id"])
    op.create_index("ix_preview_uploads_expires_at", "preview_uploads", ["expires_at"])
    op.create_table(
        "preview_usage_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("bucket", sa.String(64), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_preview_usage_bucket_time", "preview_usage_events", ["bucket", "seen_at"])
    op.create_index("ix_preview_usage_time", "preview_usage_events", ["seen_at"])


def downgrade():
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM preview_uploads WHERE lease_until > clock_timestamp()) THEN "
        "RAISE EXCEPTION 'Preview finalization is still active'; "
        "END IF; END $$"
    )
    op.drop_table("preview_usage_events")
    op.drop_table("preview_uploads")
