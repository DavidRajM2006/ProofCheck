"""sources can belong to one analysis (documents added by the user)

Revision ID: 0002
Revises: 0001
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('sources') as batch:
        batch.add_column(sa.Column('analysis_id', sa.String(length=36), nullable=True))
        batch.create_foreign_key('fk_sources_analysis_id', 'analyses', ['analysis_id'], ['id'], ondelete='CASCADE')
        batch.create_index('ix_sources_analysis_id', ['analysis_id'])


def downgrade() -> None:
    # Without the column, private documents would become shared evidence, so they are removed.
    private = "SELECT id FROM sources WHERE analysis_id IS NOT NULL"
    passages = f"SELECT id FROM evidence_passages WHERE source_id IN ({private})"
    op.execute(f"DELETE FROM assessment_evidence WHERE passage_id IN ({passages})")
    op.execute(f"DELETE FROM evidence_passages WHERE source_id IN ({private})")
    op.execute("DELETE FROM sources WHERE analysis_id IS NOT NULL")
    with op.batch_alter_table('sources') as batch:
        batch.drop_index('ix_sources_analysis_id')
        batch.drop_constraint('fk_sources_analysis_id', type_='foreignkey')
        batch.drop_column('analysis_id')
