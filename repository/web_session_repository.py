from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from models import WebSessionModel


async def create_web_session(session: AsyncSession, web_session: WebSessionModel) -> None:
    session.add(web_session)
    await session.flush()


async def get_web_session(session: AsyncSession, session_id: str):
    return await session.get(WebSessionModel, session_id)


async def delete_web_session(session: AsyncSession, session_id: str) -> None:
    await session.execute(delete(WebSessionModel).where(WebSessionModel.id == session_id))
    await session.flush()
