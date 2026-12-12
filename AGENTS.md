# Namunara backend

This project follows the workspace process in [`../readme/CONVENTIONS.md`](../readme/CONVENTIONS.md). There are no deviations. Deployment steps live in [`../readme/DEPLOYMENT.md`](../readme/DEPLOYMENT.md).

## Stack

Python 3.12, FastAPI, discord.py, SQLAlchemy 2 async, Alembic, Postgres.

## Commands

Run these from this directory.

- Install: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`
- Bot: `python3 -m bot`
- API: `python3 -m uvicorn api.main:app --reload`
- Migrate: `python3 -m alembic upgrade head`
- Test: `python3 -m pytest`
- Lint: `python3 -m ruff check .`

## Configuration

Copy `.env.example` to `.env` and set real values. Entrypoints load `.env`; repository modules never do. Live OAuth requires `DISCORD_CLIENT_SECRET`.

The public repository still has no branch protection, secret scanning, or dependency alerts. The owner must enable all three on the host.

## Verification

`ruff check .` and `pytest` run in CI. Migration checks need a scratch database. Live verification needs a test guild and a real OpenCode key and is reported as blocked until they exist. The live bot run must cover the reply quote, reaction add and remove on both sides, edit, delete, attachment, sticker, and webhook fallback cases. Unit tests and mocks cover these cases only offline.

## Risky paths

Never put real tokens in code, tests, fixtures, or docs. Do not run Alembic against a database that holds data you need without a backup. Sessions and channel config live in Postgres; treat them as user data.
