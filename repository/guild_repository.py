from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import GuildModel


async def add_guild(session: AsyncSession, new_guild: GuildModel) -> None:
    session.add(new_guild)
    await session.flush()


async def get_guild_by_id(session: AsyncSession, id: int):
    result = await session.execute(select(GuildModel).where(GuildModel.id == id))
    return result.scalar_one_or_none()


async def get_guilds_by_ids(session: AsyncSession, ids: list[int]):
    if not ids:
        return []
    result = await session.execute(select(GuildModel).where(GuildModel.id.in_(ids)))
    return result.scalars().all()


async def delete_guild(session: AsyncSession, guild: GuildModel) -> None:
    await session.delete(guild)
    await session.flush()
