from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .guild_model import GuildModel
    from .message_mapping_model import MessageMappingModel


class TranslationChannelModel(Base):
    __tablename__ = "translation_channels"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    language: Mapped[str] = mapped_column(String)

    guild_id: Mapped[int] = mapped_column(ForeignKey("guilds.id"), index=True)
    guild: Mapped["GuildModel"] = relationship(
        "GuildModel", back_populates="translation_channels"
    )
    message_mappings: Mapped[list["MessageMappingModel"]] = relationship(
        "MessageMappingModel",
        back_populates="translation_channel",
        cascade="all, delete-orphan",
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
