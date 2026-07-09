import sqlite3

import pytest
from fastapi.testclient import TestClient

import web.waitlist as waitlist
from web.main import create_app


def test_add_signup_roundtrip(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "dev@example.de", locale="de", source="footer")
    rows = sqlite3.connect(db).execute(
        "SELECT email, locale, source, consent_at FROM signups").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "dev@example.de"
    assert rows[0][3]  # consent timestamp recorded


def test_bad_email_rejected(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    with pytest.raises(ValueError):
        waitlist.add_signup(db, "not-an-email", locale="en", source="footer")


def test_overlong_email_rejected(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    # 255 chars after the local part -- one over the RFC 5321 254-char bound,
    # and it still matches the shape regex, so length is the only thing that
    # can be rejecting it.
    hostile = ("a" * 245) + "@example.com"
    assert len(hostile) > 254
    with pytest.raises(ValueError):
        waitlist.add_signup(db, hostile, locale="en", source="footer")


def test_whitespace_padded_email_stored_stripped(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "   dev@example.de  \t\n", locale="en", source="footer")
    rows = sqlite3.connect(db).execute("SELECT email FROM signups").fetchall()
    assert rows[0][0] == "dev@example.de"


def test_overlong_garbage_source_stored_as_footer(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "dev@example.de", locale="en", source="<script>alert(1)</script>" * 5)
    rows = sqlite3.connect(db).execute("SELECT source FROM signups").fetchall()
    assert rows[0][0] == "footer"


def test_valid_result_sources_stored_verbatim(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "a@example.de", locale="en", source="result:invalid:BR-DE-23-a")
    waitlist.add_signup(db, "b@example.de", locale="en", source="result:error:none")
    rows = sqlite3.connect(db).execute("SELECT email, source FROM signups ORDER BY email").fetchall()
    assert rows[0] == ("a@example.de", "result:invalid:BR-DE-23-a")
    assert rows[1] == ("b@example.de", "result:error:none")


def test_hostile_locale_falls_back_to_en(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "dev@example.de", locale="fr-CA; DROP TABLE signups;", source="footer")
    rows = sqlite3.connect(db).execute("SELECT locale FROM signups").fetchall()
    assert rows[0][0] == "en"


def test_add_signup_stores_only_privacy_safe_columns(tmp_path):
    """Privacy page promises: email, locale, source, consent timestamp only.
    No IP, no user agent, no invoice data -- assert the schema has no room
    for anything else."""
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "dev@example.de", locale="de", source="footer")
    cols = {row[1] for row in sqlite3.connect(db).execute("PRAGMA table_info(signups)")}
    assert cols == {"id", "email", "locale", "source", "consent_at"}


def test_waitlist_endpoint(tmp_path, monkeypatch):
    db = tmp_path / "wl.db"
    monkeypatch.setattr(waitlist, "DB_PATH", db)
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={
            "email": "dev@example.com", "consent": "on", "lang": "en", "source": "footer",
        }, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/?joined=1"
        assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM signups").fetchone()[0] == 1


def test_waitlist_endpoint_german_redirect(tmp_path, monkeypatch):
    db = tmp_path / "wl.db"
    monkeypatch.setattr(waitlist, "DB_PATH", db)
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={
            "email": "dev@example.de", "consent": "on", "lang": "de", "source": "result:invalid:BR-01",
        }, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/de/?joined=1"


def test_waitlist_endpoint_ignores_hostile_lang(tmp_path, monkeypatch):
    """`lang` is a user-controlled form field; the redirect target must never
    be derived from raw input (open-redirect guard) -- only the two literal
    targets are ever valid."""
    db = tmp_path / "wl.db"
    monkeypatch.setattr(waitlist, "DB_PATH", db)
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={
            "email": "dev@example.com", "consent": "on",
            "lang": "//evil.example.com", "source": "footer",
        }, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/?joined=1"


def test_waitlist_requires_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={"email": "dev@example.com", "lang": "en", "source": "footer"})
        assert r.status_code == 422
        assert sqlite3.connect(tmp_path / "wl.db").execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='signups'"
        ).fetchone()[0] == 0


def test_waitlist_requires_consent_friendly_german_page(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={"email": "dev@example.com", "lang": "de", "source": "footer"})
        assert r.status_code == 422
        assert 'lang="de"' in r.text
        assert "Bitte Einwilligung ankreuzen." in r.text


def test_waitlist_bad_email_returns_422_friendly_page(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={
            "email": "not-an-email", "consent": "on", "lang": "en", "source": "footer",
        })
        assert r.status_code == 422
        assert "That doesn&#39;t look like an email address." in r.text or \
            "That doesn't look like an email address." in r.text


def test_index_footer_has_waitlist_aside_with_footer_source(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert 'name="source" value="footer"' in r.text
        assert 'action="/waitlist"' in r.text


def test_results_page_has_waitlist_aside_with_result_source(tmp_path, monkeypatch, corpus_ubl_invoice_path):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.post("/validate", data={
            "xml_text": corpus_ubl_invoice_path.read_text(), "lang": "en", "xrechnung": "auto",
        })
        assert r.status_code == 200
        assert "result:valid:" in r.text


def test_joined_confirmation_shown_after_redirect(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.get("/", params={"joined": "1"})
        assert r.status_code == 200
        assert "Thanks" in r.text
