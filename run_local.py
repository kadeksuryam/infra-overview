"""Run the app locally with PostgreSQL.

Requires DATABASE_URL to be set, e.g.:
    DATABASE_URL=postgresql://overview:overview@localhost:5432/overview python run_local.py
"""
import os
import uvicorn

os.environ.setdefault("POLL_INTERVAL_SECONDS", "999999")

from app.main import app  # noqa: E402

print("Starting on http://127.0.0.1:8080")
uvicorn.run(app, host="127.0.0.1", port=8080)
