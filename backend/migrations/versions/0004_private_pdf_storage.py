"""Track PDF locations and durable remote cleanup."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("storage_backend", sa.String(16), server_default="local", nullable=False))
    op.add_column("documents", sa.Column("storage_scope", sa.String(255), nullable=True))
    op.create_check_constraint("ck_document_storage_location", "documents",
                               "(storage_backend = 'local' AND storage_scope IS NULL) OR "
                               "(storage_backend = 'supabase' AND storage_scope IS NOT NULL)")
    op.create_table("pending_pdf_cleanup",
                    sa.Column("storage_id", sa.Uuid(), nullable=False),
                    sa.Column("owner_id", sa.Uuid(), nullable=False),
                    sa.Column("storage_scope", sa.String(255), nullable=False),
                    sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
                    sa.PrimaryKeyConstraint("storage_id"))
    op.create_index("ix_pending_pdf_cleanup_available_at", "pending_pdf_cleanup", ["available_at"])


def downgrade():
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM documents WHERE storage_backend = 'supabase')
                OR EXISTS (SELECT 1 FROM pending_pdf_cleanup) THEN
                RAISE EXCEPTION 'Move remote PDFs and resolve pending cleanup before downgrading PDF storage.';
            END IF;
        END;
        $$;
    """)
    op.drop_table("pending_pdf_cleanup")
    op.drop_constraint("ck_document_storage_location", "documents", type_="check")
    op.drop_column("documents", "storage_scope")
    op.drop_column("documents", "storage_backend")
