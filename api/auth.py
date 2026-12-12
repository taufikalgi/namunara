import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_discord, get_session, get_settings, require_write
from api.settings import Settings
from models import WebSessionModel
from repository import web_session_repository

router = APIRouter()

STATE_COOKIE = "namunara_oauth_state"
SESSION_MAX_AGE = 7 * 24 * 60 * 60


def _cookie_options(settings: Settings, max_age: int) -> dict:
    return {
        "max_age": max_age,
        "httponly": True,
        "secure": settings.secure_cookies,
        "samesite": "lax",
        "path": "/",
    }


@router.get("/auth/discord")
async def discord_login(request: Request, settings: Settings = Depends(get_settings)):
    state = secrets.token_urlsafe(32)
    query = urlencode(
        {
            "client_id": settings.discord_client_id,
            "redirect_uri": settings.discord_redirect_uri,
            "response_type": "code",
            "scope": "identify guilds",
            "state": state,
        }
    )
    response = RedirectResponse(
        f"https://discord.com/oauth2/authorize?{query}", status_code=302
    )
    response.set_cookie(STATE_COOKIE, state, **_cookie_options(settings, 600))
    return response


@router.get("/auth/discord/callback")
async def discord_callback(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    discord=Depends(get_discord),
):
    state = request.query_params.get("state")
    code = request.query_params.get("code")
    if not state or state != request.cookies.get(STATE_COOKIE) or not code:
        raise HTTPException(status_code=401, detail="Invalid OAuth state")

    try:
        access_token = await discord.exchange_code(code)
        user = await discord.fetch_user(access_token)
    except (httpx.HTTPError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=401, detail="Discord authorization failed") from exc

    session_id = secrets.token_urlsafe(32)
    web_session = WebSessionModel(
        id=session_id,
        discord_user_id=int(user["id"]),
        access_token=access_token,
        username=user["username"],
        global_name=user.get("global_name"),
        avatar=user.get("avatar"),
        expires_at=datetime.now(UTC) + timedelta(seconds=SESSION_MAX_AGE),
    )
    await web_session_repository.create_web_session(session, web_session)
    await session.commit()

    response = RedirectResponse("/", status_code=302)
    response.delete_cookie(STATE_COOKIE, path="/")
    response.set_cookie(
        settings.session_cookie_name, session_id, **_cookie_options(settings, SESSION_MAX_AGE)
    )
    return response


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    _: None = Depends(require_write),
):
    session_id = request.cookies.get(settings.session_cookie_name)
    if session_id:
        await web_session_repository.delete_web_session(session, session_id)
        await session.commit()
    response = Response(status_code=204)
    response.delete_cookie(settings.session_cookie_name, path="/")
    return response
