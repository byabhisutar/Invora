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
# RFC 5321 4.5.3.1.3: an SMTP path (and therefore any deliverable address) is
# bounded at 254 octets. This is a shape/DoS bound, not a delivery guarantee.
_EMAIL_MAX_LEN = 254

_SUPPORTED_LOCALES = ("en", "de")

# Closed shape for `source`, mirrored from how the templates build it:
#   _waitlist.html   -> the literal "footer"
#   _results.html    -> f"result:{verdict}:{rule_id or 'none'}"
# `verdict` is always a lowercase StrEnum member (see einvoice_core.models
# .Verdict: valid/invalid/unsupported_profile/error) and `rule_id` is always
# either "none" or a rule identifier such as "BR-DE-23-a", "XSD", or
# "PROFILE-NOT-EN16931". Anything not matching this shape is hostile or
# corrupted input, not a legitimate signup context.
_SOURCE = re.compile(r"^result:[a-z_]+:[A-Za-z0-9._-]{1,64}$")
_SOURCE_MAX_LEN = 80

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


def _clean_email(email: str) -> str:
    """Strip, then validate the stripped value -- never the raw one, so
    whitespace padding can't be used to sneak past the length/shape checks
    and the value stored always matches the value that was validated."""
    email = email.strip()
    if len(email) > _EMAIL_MAX_LEN or not _EMAIL.match(email):
        raise ValueError("invalid email address")
    return email


def _clean_locale(locale: str) -> str:
    """Defense in depth: routes.py already restricts `lang` to SUPPORTED
    before it reaches here, but this module must be safe to call directly
    (e.g. from a future admin import), so it enforces its own allowlist."""
    return locale if locale in _SUPPORTED_LOCALES else "en"


def _clean_source(source: str) -> str:
    """Enforce the closed shape server-side. A mangled/hostile `source` is
    never worth losing the lead over, so on failure this falls back to the
    safe default "footer" instead of raising."""
    if source == "footer":
        return source
    if len(source) <= _SOURCE_MAX_LEN and _SOURCE.match(source):
        return source
    return "footer"


def add_signup(db_path: Path, email: str, locale: str, source: str) -> None:
    email = _clean_email(email)
    locale = _clean_locale(locale)
    source = _clean_source(source)
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO signups (email, locale, source, consent_at) VALUES (?, ?, ?, ?)",
            (email, locale, source, datetime.now(UTC).isoformat()),
        )
