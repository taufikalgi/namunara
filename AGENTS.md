# Namunara backend

This project follows the workspace process in [`../readme/CONVENTIONS.md`](../readme/CONVENTIONS.md).

## Deviations and host settings

- `main` is protected: pull requests with passing `quality` and `migrations` checks are required, linear history and conversation resolution are enforced, only squash merges are allowed, merged branches are deleted, and force pushes and deletions are blocked. Required approvals is 0 under the solo-project exception; raise it once another maintainer exists. Secret scanning, push protection, Dependabot alerts, and automated security fixes are enabled.
- The optional `impldocs/` standard from [`../readme/IMPLEMENTATION_NOTES.md`](../readme/IMPLEMENTATION_NOTES.md) is not adopted.
- Deployment follows [`../readme/DEPLOYMENT.md`](../readme/DEPLOYMENT.md). The compose services build the container `DATABASE_URL` from `POSTGRES_*`; the plain `DATABASE_URL` is for host runs.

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

Copy `.env.example` to `.env` and set real values. Entrypoints load `.env`; repository modules never do. Live OAuth requires `DISCORD_CLIENT_SECRET`. Docker Compose uses `POSTGRES_*` to build the container database URL.

## Verification

CI runs `ruff check .`, `pytest`, and the migration upgrade and downgrade checks against Postgres 16. Live verification needs a test guild and a real OpenCode key and is reported as blocked until they exist. The live bot run must cover the reply quote, reaction add and remove on both sides, edit, delete, attachment, sticker, and webhook fallback cases. Unit tests and mocks cover these cases only offline.

## Risky paths

Never put real tokens in code, tests, fixtures, or docs. Do not run Alembic against a database that holds data you need without a backup. Sessions and channel config live in Postgres; treat them as user data.

## Skills

This repository has no project-local skills. Use the workspace guide for shared process.
