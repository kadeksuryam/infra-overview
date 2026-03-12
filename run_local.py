"""Run the app locally (SQLite, no Postgres needed)."""
import os
import uvicorn

import app.main as main_mod

from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.config import load_config_from_env
from app.crypto import Crypto
from app.db import Database
from app.scheduler import Scheduler


@asynccontextmanager
async def local_lifespan(app: FastAPI):
    os.environ.setdefault("DATABASE_PATH", "data/overview.db")
    os.environ.setdefault("POLL_INTERVAL_SECONDS", "999999")

    config = load_config_from_env()
    db = Database(config.database_url or config.database_path)
    await db.connect()
    crypto = Crypto(key_path="data/.encryption_key")
    app.state.db = db
    app.state.config = config
    app.state.crypto = crypto
    scheduler = Scheduler(config, db, crypto)
    app.state.scheduler = scheduler
    await scheduler.run_once()
    yield
    await db.close()

main_mod.app.router.lifespan_context = local_lifespan

print("Starting on http://127.0.0.1:8080")
uvicorn.run(main_mod.app, host="127.0.0.1", port=8080)
