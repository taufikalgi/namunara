from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_discord, get_session, get_settings, require_user, require_write
from api.discord_client import DiscordClient, has_manage_permission
from api.settings import Settings
from repository import guild_repository, translation_channel_repository
from services.languages import LANGUAGES, is_valid_language

router = APIRouter()

BOT_PERMISSIONS = 536988736


class LanguageBody(BaseModel):
    language: str


class ApiUser(BaseModel):
    id: str
    username: str
    global_name: str | None
    avatar_url: str | None


class MeResponse(BaseModel):
    user: ApiUser
    install_url: str


class GuildResponse(BaseModel):
    id: str
    name: str
    icon_url: str | None


class GuildsResponse(BaseModel):
    guilds: list[GuildResponse]


class GuildIdentity(BaseModel):
    id: str
    name: str


class ChannelResponse(BaseModel):
    id: str
    name: str
    position: int
    category_id: str | None
    category_name: str | None
    language: str | None


class GuildChannelsResponse(BaseModel):
    guild: GuildIdentity
    channels: list[ChannelResponse]


class ChannelWrapperResponse(BaseModel):
    channel: ChannelResponse


def _as_int(value) -> int:
    return int(value)


def _icon_url(guild_id: str, icon: str | None) -> str | None:
    if not icon:
        return None
    return f"https://cdn.discordapp.com/icons/{guild_id}/{icon}.png"


def _avatar_url(user_id: str, avatar: str | None) -> str | None:
    if not avatar:
        return None
    return f"https://cdn.discordapp.com/avatars/{user_id}/{avatar}.png"


def _install_url(settings: Settings) -> str:
    query = urlencode(
        {
            "client_id": settings.discord_client_id,
            "permissions": BOT_PERMISSIONS,
            "scope": "bot applications.commands",
        }
    )
    return f"https://discord.com/oauth2/authorize?{query}"


async def _managed_guilds(web_session, discord: DiscordClient) -> list[dict]:
    try:
        guilds = await discord.fetch_user_guilds(web_session.access_token)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            raise HTTPException(status_code=401, detail="Discord session expired") from exc
        raise HTTPException(status_code=502, detail="Discord unavailable") from exc
    return [guild for guild in guilds if has_manage_permission(guild.get("permissions", 0))]


async def _require_guild(
    guild_id: int, web_session, discord: DiscordClient, session: AsyncSession
) -> dict:
    guilds = await _managed_guilds(web_session, discord)
    guild = next((item for item in guilds if _as_int(item["id"]) == guild_id), None)
    if guild is None:
        raise HTTPException(status_code=403, detail="Missing permission")
    if await guild_repository.get_guild_by_id(session, guild_id) is None:
        raise HTTPException(status_code=403, detail="Bot is not in this guild")
    return guild


async def _bot_channels(guild_id: int, discord: DiscordClient) -> list[dict]:
    try:
        return await discord.fetch_bot_guild_channels(guild_id)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (401, 403, 404):
            raise HTTPException(status_code=403, detail="Bot is not in this guild") from exc
        raise HTTPException(status_code=502, detail="Discord unavailable") from exc


def _categories(channels: list[dict]) -> dict[str, str]:
    return {
        str(channel["id"]): channel["name"]
        for channel in channels
        if channel.get("type") == 4
    }


def _channel_dict(channel: dict, categories: dict[str, str], language: str | None) -> dict:
    parent_id = channel.get("parent_id")
    category_id = str(parent_id) if parent_id else None
    return {
        "id": str(channel["id"]),
        "name": channel["name"],
        "position": channel.get("position", 0),
        "category_id": category_id,
        "category_name": categories.get(category_id) if category_id else None,
        "language": language,
    }


@router.get("/me", response_model=MeResponse)
async def me(
    web_session=Depends(require_user), settings: Settings = Depends(get_settings)
):
    user_id = str(web_session.discord_user_id)
    return {
        "user": {
            "id": user_id,
            "username": web_session.username,
            "global_name": web_session.global_name,
            "avatar_url": _avatar_url(user_id, web_session.avatar),
        },
        "install_url": _install_url(settings),
    }


@router.get("/languages")
async def languages():
    return {"languages": list(LANGUAGES)}


@router.get("/guilds", response_model=GuildsResponse)
async def guilds(
    web_session=Depends(require_user),
    session: AsyncSession = Depends(get_session),
    discord: DiscordClient = Depends(get_discord),
):
    managed = await _managed_guilds(web_session, discord)
    ids = [_as_int(guild["id"]) for guild in managed]
    installed = {guild.id for guild in await guild_repository.get_guilds_by_ids(session, ids)}
    return {
        "guilds": [
            {
                "id": str(guild["id"]),
                "name": guild["name"],
                "icon_url": _icon_url(str(guild["id"]), guild.get("icon")),
            }
            for guild in managed
            if _as_int(guild["id"]) in installed
        ]
    }


@router.get("/guilds/{guild_id}/channels", response_model=GuildChannelsResponse)
async def channels(
    guild_id: int,
    web_session=Depends(require_user),
    session: AsyncSession = Depends(get_session),
    discord: DiscordClient = Depends(get_discord),
):
    guild = await _require_guild(guild_id, web_session, discord, session)
    all_channels = await _bot_channels(guild_id, discord)
    categories = _categories(all_channels)
    rows = await translation_channel_repository.get_translation_channel_by_guild_id(
        session, guild_id
    )
    languages_by_channel = {row.id: row.language for row in rows}
    return {
        "guild": {"id": str(guild_id), "name": guild["name"]},
        "channels": [
            _channel_dict(channel, categories, languages_by_channel.get(_as_int(channel["id"])))
            for channel in all_channels
            if channel.get("type") == 0
        ],
    }


@router.put("/guilds/{guild_id}/channels/{channel_id}", response_model=ChannelWrapperResponse)
async def set_channel_language(
    guild_id: int,
    channel_id: int,
    body: LanguageBody,
    _: None = Depends(require_write),
    web_session=Depends(require_user),
    session: AsyncSession = Depends(get_session),
    discord: DiscordClient = Depends(get_discord),
):
    if not is_valid_language(body.language):
        raise HTTPException(status_code=400, detail="Unknown language")
    await _require_guild(guild_id, web_session, discord, session)
    all_channels = await _bot_channels(guild_id, discord)
    target = next(
        (
            channel
            for channel in all_channels
            if _as_int(channel["id"]) == channel_id and channel.get("type") == 0
        ),
        None,
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    await translation_channel_repository.upsert_translation_channel(
        session, channel_id, guild_id, body.language
    )
    await session.commit()
    return {
        "channel": _channel_dict(
            target, _categories(all_channels), body.language
        )
    }


@router.delete("/guilds/{guild_id}/channels/{channel_id}", status_code=204)
async def remove_channel_language(
    guild_id: int,
    channel_id: int,
    _: None = Depends(require_write),
    web_session=Depends(require_user),
    session: AsyncSession = Depends(get_session),
    discord: DiscordClient = Depends(get_discord),
):
    await _require_guild(guild_id, web_session, discord, session)
    all_channels = await _bot_channels(guild_id, discord)
    if not any(
        _as_int(channel["id"]) == channel_id and channel.get("type") == 0
        for channel in all_channels
    ):
        raise HTTPException(status_code=404, detail="Channel not found")
    await translation_channel_repository.delete_translation_channel(session, channel_id)
    await session.commit()
    return Response(status_code=204)
