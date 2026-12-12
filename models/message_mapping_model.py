from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .translation_channel_model import TranslationChannelModel


class MessageMappingModel(Base):
    __tablename__ = "message_mappings"
    __table_args__ = (
        Index(
            "ix_message_mappings_original_translation",
            "original_message_id",
            "translation_channel_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    original_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    original_channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    translated_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    language: Mapped[str] = mapped_column(Text, nullable=False, default="")

    translation_channel_id: Mapped[int] = mapped_column(
        ForeignKey("translation_channels.id", ondelete="CASCADE")
    )
    translation_channel: Mapped["TranslationChannelModel"] = relationship(
        "TranslationChannelModel"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
