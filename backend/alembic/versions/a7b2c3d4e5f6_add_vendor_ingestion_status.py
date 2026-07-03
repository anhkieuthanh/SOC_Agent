"""add_vendor_ingestion_status

Revision ID: a7b2c3d4e5f6
Revises: 54369c51b089
Create Date: 2026-07-03 13:38:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '54369c51b089'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add ingestion tracking columns to vendor_documents."""
    op.add_column('vendor_documents', sa.Column('ingestion_status', sa.String(50), server_default='PENDING', nullable=True))
    op.add_column('vendor_documents', sa.Column('ingestion_error', sa.TEXT(), nullable=True))
    
    # Make hindsight_doc_id nullable (it's not set until ingestion completes)
    op.alter_column('vendor_documents', 'hindsight_doc_id',
                     existing_type=sa.String(100),
                     nullable=True)


def downgrade() -> None:
    """Remove ingestion tracking columns from vendor_documents."""
    op.alter_column('vendor_documents', 'hindsight_doc_id',
                     existing_type=sa.String(100),
                     nullable=False)
    op.drop_column('vendor_documents', 'ingestion_error')
    op.drop_column('vendor_documents', 'ingestion_status')
