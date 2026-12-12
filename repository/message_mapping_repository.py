from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import MessageMappingModel


async def add_translation(session: AsyncSession, new_mapping: MessageMappingModel) -> None:
    session.add(new_mapping)
    await session.flush()


async def get_mappings_by_original_message_id(
    session: AsyncSession, original_message_id: int
):
    result = await session.execute(
        select(MessageMappingModel).where(
            MessageMappingModel.original_message_id == original_message_id
        )
    )
    return result.scalars().all()


async def get_mapping_by_original_and_channel(
    session: AsyncSession, original_message_id: int, translation_channel_id: int
):
    result = await session.execute(
        select(MessageMappingModel).where(
            MessageMappingModel.original_message_id == original_message_id,
            MessageMappingModel.translation_channel_id == translation_channel_id,
        )
    )
    return result.scalar_one_or_none()


async def get_mappings_by_translated_message_id(
    session: AsyncSession, translated_message_id: int
):
    result = await session.execute(
        select(MessageMappingModel).where(
            MessageMappingModel.translated_message_id == translated_message_id
        )
    )
    return result.scalars().all()


async def get_mappings_by_message_id(session: AsyncSession, message_id: int):
    result = await session.execute(
        select(MessageMappingModel).where(
            or_(
                MessageMappingModel.original_message_id == message_id,
                MessageMappingModel.translated_message_id == message_id,
            )
        )
    )
    return result.scalars().all()


async def get_mappings_by_message_ids(session: AsyncSession, message_ids: list[int]):
    if not message_ids:
        return []
    result = await session.execute(
        select(MessageMappingModel).where(
            or_(
                MessageMappingModel.original_message_id.in_(message_ids),
                MessageMappingModel.translated_message_id.in_(message_ids),
            )
        )
    )
    return result.scalars().all()


async def delete_mappings_by_ids(session: AsyncSession, mapping_ids: list[int]) -> None:
    if not mapping_ids:
        return
    await session.execute(
        delete(MessageMappingModel).where(MessageMappingModel.id.in_(mapping_ids))
    )
    await session.flush()
