import httpx

ADMINISTRATOR = 1 << 3
MANAGE_GUILD = 1 << 5


def has_manage_permission(permissions: int | str) -> bool:
    try:
        bits = int(permissions)
    except (TypeError, ValueError):
        return False
    return bool(bits & (ADMINISTRATOR | MANAGE_GUILD))


class DiscordClient:
    def __init__(
        self,
        *,
        bot_token: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.bot_token = bot_token
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._client = http_client or httpx.AsyncClient(base_url="https://discord.com/api")

    async def aclose(self) -> None:
        await self._client.aclose()

    async def exchange_code(self, code: str) -> str:
        response = await self._client.post(
            "/oauth2/token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "scope": "identify guilds",
            },
        )
        response.raise_for_status()
        return response.json()["access_token"]

    async def fetch_user(self, access_token: str) -> dict:
        return await self._get("/v10/users/@me", access_token)

    async def fetch_user_guilds(self, access_token: str) -> list[dict]:
        return await self._get("/v10/users/@me/guilds", access_token)

    async def fetch_bot_guild_channels(self, guild_id: int) -> list[dict]:
        return await self._get(f"/v10/guilds/{guild_id}/channels", self.bot_token, scheme="Bot")

    async def _get(self, path: str, token: str, *, scheme: str = "Bearer"):
        response = await self._client.get(path, headers={"Authorization": f"{scheme} {token}"})
        response.raise_for_status()
        return response.json()
