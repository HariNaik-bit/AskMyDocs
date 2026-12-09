"""Add operator-reviewed enrollment, consent and document approvals."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("release_invitations",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("email_digest", sa.String(64), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.create_table("release_consents",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("policy_version", sa.String(64), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.create_index("ix_release_consents_accepted_at", "release_consents", ["accepted_at"])
    op.create_table("release_document_approvals",
        sa.Column("content_hash", sa.String(64), primary_key=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    # Never silently discard the evidence used to admit a release account.
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM release_consents) "
               "OR EXISTS (SELECT 1 FROM release_invitations) "
               "OR EXISTS (SELECT 1 FROM release_document_approvals) THEN "
               "RAISE EXCEPTION 'Release admission data must be preserved'; END IF; END $$")
    op.drop_table("release_document_approvals")
    op.drop_index("ix_release_consents_accepted_at", table_name="release_consents")
    op.drop_table("release_consents")
    op.drop_table("release_invitations")
