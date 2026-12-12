# Namunara backend

This project follows the workspace process in [`../readme/CONVENTIONS.md`](../readme/CONVENTIONS.md). There are no deviations.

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

Copy `.env.example` to `.env` and set real values. Entrypoints load `.env`; repository modules never do.

## Verification

`ruff check .` and `pytest` run in CI. Migration checks need a scratch database. Live Discord login and translation need a test guild and credentials and are reported as blocked when unavailable.

## Risky paths

Never put real tokens in code, tests, fixtures, or docs. Do not run Alembic against a database that holds data you need without a backup. Sessions and channel config live in Postgres; treat them as user data.
