from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from api.settings import Settings
from models import WebSessionModel
from repository import web_session_repository
from repository.db import async_session


async def get_session():
    async with async_session() as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_discord(request: Request):
    return request.app.state.discord


def require_write(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if request.headers.get("origin") != settings.web_origin:
        raise HTTPException(status_code=403, detail="Invalid origin")


async def require_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> WebSessionModel:
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        raise HTTPException(status_code=401, detail="Not signed in")
    web_session = await web_session_repository.get_web_session(session, session_id)
    if web_session is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    expires_at = web_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=401, detail="Session expired")
    return web_session
