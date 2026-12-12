from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import TranslationChannelModel


async def upsert_translation_channel(
    session: AsyncSession, channel_id: int, guild_id: int, language: str
) -> TranslationChannelModel:
    channel = await session.get(TranslationChannelModel, channel_id)
    if channel is None:
        channel = TranslationChannelModel(
            id=channel_id, guild_id=guild_id, language=language
        )
        session.add(channel)
    else:
        channel.guild_id = guild_id
        channel.language = language
    await session.flush()
    return channel


async def get_translation_channel_by_guild_id(session: AsyncSession, guild_id: int):
    result = await session.execute(
        select(TranslationChannelModel).where(TranslationChannelModel.guild_id == guild_id)
    )
    return result.scalars().all()


async def get_translation_channel_by_id(session: AsyncSession, channel_id: int):
    return await session.get(TranslationChannelModel, channel_id)


async def delete_translation_channel(session: AsyncSession, channel_id: int) -> None:
    channel = await session.get(TranslationChannelModel, channel_id)
    if channel is not None:
        await session.delete(channel)
        await session.flush()
