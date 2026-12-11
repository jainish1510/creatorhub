"""indexes for asset lookups (parent, sha256, deleted)

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_assets_parent_asset_id", "assets", ["parent_asset_id"])
    op.create_index("ix_assets_sha256", "assets", ["sha256"])
    op.create_index("ix_assets_deleted", "assets", ["deleted"])


def downgrade() -> None:
    op.drop_index("ix_assets_deleted", "assets")
    op.drop_index("ix_assets_sha256", "assets")
    op.drop_index("ix_assets_parent_asset_id", "assets")
