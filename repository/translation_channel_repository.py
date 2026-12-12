from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import TranslationChannelModel


async def add_translation_channel(
    session: AsyncSession, new_translation_channel: TranslationChannelModel
):
    session.add(new_translation_channel)
    await session.commit()


async def get_translation_channel_by_guild_id(session: AsyncSession, guild_id: int):
    try:
        result = await session.execute(
            select(TranslationChannelModel).where(
                TranslationChannelModel.guild_id == guild_id
            )
        )
        return result.scalars().all()

    except Exception as e:
        print(f"Error fetching translations channels for guild {guild_id}: {e}")
        return []


async def get_id_by_channel_id(session: AsyncSession, channel_id: int):
    try:
        result = await session.execute(
            select(TranslationChannelModel.id).where(
                TranslationChannelModel.channel_id == channel_id
            )
        )
        return result.scalars().first()

    except Exception as e:
        print(f"Error fetching translation channel for channel_id {channel_id}: {e}")
        return None
