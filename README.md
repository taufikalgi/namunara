# Namunara backend

The backend has two entrypoints with one Postgres database.

The Discord bot translates human messages from configured channels into every other configured channel's language. It posts under the original author's name and avatar, and mirrors edits, replies, reactions, deletes, attachments, and stickers.

The FastAPI API handles Discord login, session cookies, guild and channel configuration, and health checks. The web console in `../namunara-fe` calls it under `/api`.

## Run

Copy `.env.example` to `.env` and set real values. Live OAuth needs `DISCORD_CLIENT_SECRET`. The container commands use `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` to build the database URL; `DATABASE_URL` is for host runs.

- Install: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`
- Bot: `python3 -m bot`
- API: `python3 -m uvicorn api.main:app --host 0.0.0.0 --port 8000`
- Containers: `docker compose up --build -d` runs both `bot` and `api`
- Makefile: `make up`, `make down`, `make restart`, `make logs`

## Test and lint

- Test: `python3 -m pytest` (plain `pytest` works too)
- Lint: `python3 -m ruff check .`

## Migrations

- Apply: `python3 -m alembic upgrade head`
- Roll back one revision: `python3 -m alembic downgrade -1`

Back up the database before a downgrade against data you need.

## Deploy

See [`../readme/DEPLOYMENT.md`](../readme/DEPLOYMENT.md).

## Freeze requirement

- `pip freeze > requirements.txt`
