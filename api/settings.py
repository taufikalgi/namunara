from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    discord_token: str = ""
    discord_client_id: str = ""
    discord_client_secret: str = ""
    discord_redirect_uri: str = "http://localhost:5173/api/auth/discord/callback"
    session_cookie_name: str = "namunara_session"
    web_origin: str = "http://localhost:5173"

    @property
    def secure_cookies(self) -> bool:
        return self.web_origin.startswith("https://")
