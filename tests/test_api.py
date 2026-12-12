import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from api.deps import get_session
from api.discord_client import DiscordClient, has_manage_permission
from api.main import app
from api.settings import Settings
from models import Base, GuildModel, TranslationChannelModel, WebSessionModel

GUILDS = [
    {"id": "100", "name": "Test Guild", "icon": None, "permissions": "8"},
    {"id": "200", "name": "No Permission", "icon": None, "permissions": "0"},
    {"id": "300", "name": "Bot Missing", "icon": "abc", "permissions": "32"},
]
CHANNELS = [
    {"id": "1", "name": "welcome", "type": 0, "position": 0, "parent_id": None},
    {"id": "2", "name": "japanese", "type": 0, "position": 1, "parent_id": "9"},
    {"id": "9", "name": "Languages", "type": 4, "position": 2, "parent_id": None},
]


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
async def api(db):
    async def override_session():
        async with db() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        discord_client_id="client-id",
        discord_client_secret="client-secret",
        web_origin="http://localhost:5173",
        session_cookie_name="namunara_session",
    )
    app.state.settings = settings
    app.state.discord = DiscordClient(
        bot_token="bot-token",
        client_id="client-id",
        client_secret="client-secret",
        redirect_uri=settings.discord_redirect_uri,
        http_client=httpx.AsyncClient(base_url="https://discord.com/api"),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db, settings
    app.dependency_overrides.clear()
    await app.state.discord.aclose()


@pytest.fixture
async def signed_in(api):
    client, db, _ = api
    async with db() as session:
        session.add(
            WebSessionModel(
                id="session-1",
                discord_user_id=123,
                access_token="user-token",
                username="mina",
                global_name="Mina",
                avatar="hash",
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        session.add(GuildModel(id=100, name="Test Guild"))
        await session.commit()
    client.cookies.set("namunara_session", "session-1")
    return {"namunara_session": "session-1"}


@pytest.fixture
def discord_api():
    with respx.mock(assert_all_called=False) as router:
        router.post("https://discord.com/api/oauth2/token").mock(
            return_value=httpx.Response(200, json={"access_token": "user-token"})
        )
        router.get("https://discord.com/api/v10/users/@me").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "123",
                    "username": "mina",
                    "global_name": "Mina",
                    "avatar": "hash",
                },
            )
        )
        router.get("https://discord.com/api/v10/users/@me/guilds").mock(
            return_value=httpx.Response(200, json=GUILDS)
        )
        router.get("https://discord.com/api/v10/guilds/100/channels").mock(
            return_value=httpx.Response(200, json=CHANNELS)
        )
        yield router


def test_permission_bits_accept_administrator_and_manage_guild():
    assert has_manage_permission(8)
    assert has_manage_permission(32)
    assert not has_manage_permission(1024)
    assert not has_manage_permission("not-a-number")


def test_api_import_loads_dotenv_before_the_database_module(tmp_path):
    (tmp_path / ".env").write_text("DATABASE_URL=sqlite+aiosqlite:///:memory:\n")
    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])

    result = subprocess.run(
        [sys.executable, "-c", "import api.main"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr


async def test_bot_and_user_endpoints_use_their_own_auth_schemes():
    with respx.mock(assert_all_called=True) as router:
        channels = router.get("https://discord.com/api/v10/guilds/100/channels").mock(
            return_value=httpx.Response(200, json=[])
        )
        user = router.get("https://discord.com/api/v10/users/@me").mock(
            return_value=httpx.Response(200, json={"id": "123"})
        )
        async with httpx.AsyncClient(base_url="https://discord.com/api") as client:
            discord = DiscordClient(
                bot_token="bot-token",
                client_id="client-id",
                client_secret="client-secret",
                redirect_uri="http://localhost/callback",
                http_client=client,
            )
            assert await discord.fetch_bot_guild_channels(100) == []
            assert await discord.fetch_user("user-token") == {"id": "123"}

    assert channels.calls[0].request.headers["Authorization"] == "Bot bot-token"
    assert user.calls[0].request.headers["Authorization"] == "Bearer user-token"


async def test_health_and_readiness(api):
    client, _, _ = api

    assert (await client.get("/healthz")).json() == {"status": "ok"}
    assert (await client.get("/readyz")).json() == {"status": "ok"}


async def test_auth_redirect_sets_state_cookie(api):
    client, _, _ = api

    response = await client.get("/api/auth/discord", follow_redirects=False)

    assert response.status_code == 302
    assert "client_id=client-id" in response.headers["location"]
    assert "scope=identify+guilds" in response.headers["location"]
    assert client.cookies.get("namunara_oauth_state")


async def test_callback_rejects_a_mismatched_state(api, discord_api):
    client, _, _ = api

    response = await client.get(
        "/api/auth/discord/callback?code=abc&state=wrong", follow_redirects=False
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid OAuth state"}


async def test_callback_stores_a_session_and_sets_cookie(api, discord_api):
    client, db, _ = api
    client.cookies.set("namunara_oauth_state", "expected-state")

    response = await client.get(
        "/api/auth/discord/callback?code=abc&state=expected-state",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == "/"
    assert client.cookies.get("namunara_session")
    async with db() as session:
        stored = await session.get(WebSessionModel, client.cookies["namunara_session"])
        assert stored.discord_user_id == 123
        assert stored.access_token == "user-token"


async def test_me_requires_a_session_and_returns_user_shape(api, discord_api, signed_in):
    client, _, _ = api

    client.cookies.clear()
    assert (await client.get("/api/me")).status_code == 401
    client.cookies.set("namunara_session", "session-1")
    response = await client.get("/api/me")
    body = response.json()
    assert body["user"] == {
        "id": "123",
        "username": "mina",
        "global_name": "Mina",
        "avatar_url": "https://cdn.discordapp.com/avatars/123/hash.png",
    }
    assert isinstance(body["user"]["id"], str)
    assert isinstance(body["install_url"], str)
    assert "client_id=client-id" in body["install_url"]


async def test_me_rejects_an_expired_session(api, discord_api, signed_in):
    client, db, _ = api
    async with db() as session:
        stored = await session.get(WebSessionModel, "session-1")
        stored.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    response = await client.get("/api/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Session expired"


async def test_languages_returns_canonical_names(api):
    client, _, _ = api

    body = (await client.get("/api/languages")).json()

    assert "Japanese" in body["languages"]
    assert "English" in body["languages"]


async def test_error_bodies_keep_a_string_detail(api, discord_api, signed_in):
    client, _, _ = api

    client.cookies.clear()
    missing_session = await client.get("/api/guilds")
    assert missing_session.status_code == 401
    assert isinstance(missing_session.json()["detail"], str)

    client.cookies.set("namunara_session", "session-1")
    forbidden = await client.get("/api/guilds/300/channels")
    assert forbidden.status_code == 403
    assert isinstance(forbidden.json()["detail"], str)


async def test_guilds_filters_permission_and_bot_install(api, discord_api, signed_in):
    client, _, _ = api

    body = (await client.get("/api/guilds")).json()

    assert body["guilds"] == [{"id": "100", "name": "Test Guild", "icon_url": None}]
    assert isinstance(body["guilds"][0]["id"], str)


async def test_channels_group_by_category_and_show_language(api, discord_api, signed_in):
    client, db, _ = api
    async with db() as session:
        session.add(TranslationChannelModel(id=2, guild_id=100, language="Japanese"))
        await session.commit()

    body = (await client.get("/api/guilds/100/channels")).json()

    assert body["guild"] == {"id": "100", "name": "Test Guild"}
    assert isinstance(body["guild"]["id"], str)
    assert body["channels"][0] == {
        "id": "1",
        "name": "welcome",
        "position": 0,
        "category_id": None,
        "category_name": None,
        "language": None,
    }
    assert isinstance(body["channels"][0]["id"], str)
    assert body["channels"][1]["category_id"] == "9"
    assert isinstance(body["channels"][1]["category_id"], str)
    assert body["channels"][1]["category_name"] == "Languages"
    assert body["channels"][1]["language"] == "Japanese"


async def test_channel_writes_require_the_web_origin(api, discord_api, signed_in):
    client, _, _ = api
    url = "/api/guilds/100/channels/1"

    assert (await client.put(url, json={"language": "French"})).status_code == 403
    assert (
        await client.put(
            url,
            json={"language": "French"},
            headers={"Origin": "https://evil.example"},
        )
    ).status_code == 403


async def test_put_channel_upserts_language(api, discord_api, signed_in):
    client, db, _ = api
    headers = {"Origin": "http://localhost:5173"}
    url = "/api/guilds/100/channels/1"

    first = await client.put(
        url, json={"language": "French"}, headers=headers
    )
    second = await client.put(
        url, json={"language": "Japanese"}, headers=headers
    )

    assert first.status_code == 200
    assert first.json()["channel"] == {
        "id": "1",
        "name": "welcome",
        "position": 0,
        "category_id": None,
        "category_name": None,
        "language": "French",
    }
    assert isinstance(first.json()["channel"]["id"], str)
    assert second.json()["channel"]["language"] == "Japanese"
    async with db() as session:
        stored = await session.get(TranslationChannelModel, 1)
        assert stored.language == "Japanese"


async def test_put_channel_rejects_unknown_language(api, discord_api, signed_in):
    client, _, _ = api

    response = await client.put(
        "/api/guilds/100/channels/1",
        json={"language": "Klingon"},
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown language"


async def test_delete_channel_removes_configuration(api, discord_api, signed_in):
    client, db, _ = api
    async with db() as session:
        session.add(TranslationChannelModel(id=1, guild_id=100, language="French"))
        await session.commit()

    response = await client.delete(
        "/api/guilds/100/channels/1",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 204
    async with db() as session:
        assert await session.get(TranslationChannelModel, 1) is None


async def test_logout_clears_the_session(api, signed_in):
    client, db, _ = api

    response = await client.post(
        "/api/auth/logout",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 204
    async with db() as session:
        assert await session.get(WebSessionModel, "session-1") is None
