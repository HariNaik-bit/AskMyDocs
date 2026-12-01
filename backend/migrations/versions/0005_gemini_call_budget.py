"""Persist outbound Gemini call reservations across process restarts."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gemini_call_reservations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gemini_call_reservations_reserved_at", "gemini_call_reservations", ["reserved_at"])


def downgrade():
    op.drop_table("gemini_call_reservations")
