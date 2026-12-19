"""One direct application per user and job (stops double-submits)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("uq_submissions_user_job", "submissions", ["user_id", "job_id"], unique=True)


def downgrade():
    op.drop_index("uq_submissions_user_job", table_name="submissions")
