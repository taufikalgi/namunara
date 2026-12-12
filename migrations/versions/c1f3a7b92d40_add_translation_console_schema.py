"""add translation console schema

Revision ID: c1f3a7b92d40
Revises: 5cadbf085756
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1f3a7b92d40"
down_revision: Union[str, None] = "5cadbf085756"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MAPPING_FK = "message_mappings_translation_channel_id_fkey"
MAPPING_UNIQUE = "ix_message_mappings_original_translation"
MAPPING_TRANSLATED_INDEX = "ix_message_mappings_translated_message_id"
CHANNEL_GUILD_INDEX = "ix_translation_channels_guild_id"
SESSION_EXPIRY_INDEX = "ix_web_sessions_expires_at"


def upgrade() -> None:
    op.alter_column(
        "message_mappings",
        "id",
        existing_type=sa.Integer(),
        type_=sa.BigInteger(),
        existing_nullable=False,
    )
    op.add_column("message_mappings", sa.Column("language", sa.Text(), nullable=True))
    op.execute(
        "UPDATE translation_channels SET language = 'English' "
        "WHERE lower(language) = 'english'"
    )
    op.execute(
        "UPDATE translation_channels SET language = 'Indonesian' "
        "WHERE lower(language) = 'indonesian'"
    )
    op.execute(
        "UPDATE message_mappings SET language = translation_channels.language "
        "FROM translation_channels "
        "WHERE translation_channels.id = message_mappings.translation_channel_id"
    )
    op.execute(
        "UPDATE message_mappings SET language = 'English' "
        "WHERE lower(language) = 'english'"
    )
    op.execute(
        "UPDATE message_mappings SET language = 'Indonesian' "
        "WHERE lower(language) = 'indonesian'"
    )
    op.create_index(
        MAPPING_UNIQUE,
        "message_mappings",
        ["original_message_id", "translation_channel_id"],
        unique=True,
    )
    op.create_index(
        MAPPING_TRANSLATED_INDEX, "message_mappings", ["translated_message_id"]
    )
    op.create_index(CHANNEL_GUILD_INDEX, "translation_channels", ["guild_id"])
    op.drop_constraint(MAPPING_FK, "message_mappings", type_="foreignkey")
    op.create_foreign_key(
        MAPPING_FK,
        "message_mappings",
        "translation_channels",
        ["translation_channel_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_table(
        "web_sessions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("discord_user_id", sa.BigInteger(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("global_name", sa.String(), nullable=True),
        sa.Column("avatar", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(SESSION_EXPIRY_INDEX, "web_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_index(SESSION_EXPIRY_INDEX, table_name="web_sessions")
    op.drop_table("web_sessions")
    op.drop_constraint(MAPPING_FK, "message_mappings", type_="foreignkey")
    op.create_foreign_key(
        MAPPING_FK,
        "message_mappings",
        "translation_channels",
        ["translation_channel_id"],
        ["id"],
    )
    op.drop_index(MAPPING_TRANSLATED_INDEX, table_name="message_mappings")
    op.drop_index(CHANNEL_GUILD_INDEX, table_name="translation_channels")
    op.drop_index(MAPPING_UNIQUE, table_name="message_mappings")
    op.drop_column("message_mappings", "language")
    op.alter_column(
        "message_mappings",
        "id",
        existing_type=sa.BigInteger(),
        type_=sa.Integer(),
        existing_nullable=False,
    )
