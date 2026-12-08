"""add document parse_error_code

Revision ID: b2a10c0de001
Revises: 979e594d0ef1
"""
from alembic import op
import sqlalchemy as sa

revision = "b2a10c0de001"
down_revision = "979e594d0ef1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("parse_error_code", sa.String(length=50), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_column("parse_error_code")
