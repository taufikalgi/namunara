from dotenv import load_dotenv

load_dotenv()

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import router as auth_router
from api.deps import get_session
from api.discord_client import DiscordClient
from api.routes import router as api_router
from api.settings import Settings

settings = Settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await app.state.discord.aclose()


app = FastAPI(lifespan=lifespan)
app.state.settings = settings
app.state.discord = DiscordClient(
    bot_token=settings.discord_token,
    client_id=settings.discord_client_id,
    client_secret=settings.discord_client_secret,
    redirect_uri=settings.discord_redirect_uri,
)
app.include_router(auth_router, prefix="/api")
app.include_router(api_router, prefix="/api")


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz(session: AsyncSession = Depends(get_session)):
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ok"}
