"""create message mapping model

Revision ID: dc32051ba3b2
Revises: 3aae78945837
Create Date: 2026-01-25 12:12:02.721821
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "dc32051ba3b2"
down_revision: Union[str, None] = "3aae78945837"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "message_mappings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("original_message_id", sa.BigInteger(), nullable=False),
        sa.Column("original_channel_id", sa.BigInteger(), nullable=False),
        sa.Column("translated_message_id", sa.BigInteger(), nullable=False),
        sa.Column("translation_channel_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["translation_channel_id"],
            ["translation_channels.id"],
            name="message_mappings_translation_channel_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("message_mappings")
