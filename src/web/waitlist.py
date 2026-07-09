"""SQLite-backed waitlist signup store.

This is the one intentional persistent store in the whole app (see Global
Constraints in the implementation plan: invoice bytes are stateless and
never touch disk). Only privacy-safe columns are ever written -- email,
locale, source, and a consent timestamp -- matching exactly what the
privacy page promises. No IP address, no user agent, no invoice content.
"""

import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

# Read from the environment once at import time as the default, but callers
# (routes.py) must always read `waitlist.DB_PATH` at request time rather than
# capturing it in a function signature/closure, so tests can monkeypatch it.
DB_PATH = Path(os.environ.get("WAITLIST_DB", "data/waitlist.db"))

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_SCHEMA = """CREATE TABLE IF NOT EXISTS signups (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL,
    locale TEXT,
    source TEXT,
    consent_at TEXT NOT NULL
)"""


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(_SCHEMA)


def add_signup(db_path: Path, email: str, locale: str, source: str) -> None:
    if not _EMAIL.match(email):
        raise ValueError("invalid email address")
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO signups (email, locale, source, consent_at) VALUES (?, ?, ?, ?)",
            (email.strip(), locale, source, datetime.now(UTC).isoformat()),
        )
