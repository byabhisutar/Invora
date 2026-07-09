import pytest
from fastapi.testclient import TestClient

from web.i18n import translate
from web.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def test_translate_lookup_and_fallbacks():
    assert translate("de", "form.validate_button") == "Prüfen"
    assert translate("en", "form.validate_button") == "Validate"
    assert translate("fr", "form.validate_button") == "Validate"   # fallback en
    assert translate("en", "no.such.key") == "no.such.key"         # fallback key


def test_german_index(client):
    r = client.get("/de/")
    assert r.status_code == 200
    assert 'lang="de"' in r.text
    assert "Prüfen" in r.text


def test_hreflang_pair_on_both_indexes(client):
    for path in ("/", "/de/"):
        r = client.get(path)
        assert 'hreflang="en"' in r.text and 'hreflang="de"' in r.text


def test_legal_pages_exist_in_both_languages(client):
    for path in ("/privacy", "/de/privacy", "/imprint", "/de/imprint"):
        assert client.get(path).status_code == 200


def test_lang_cookie_set(client):
    r = client.get("/de/")
    assert r.cookies.get("lang") == "de"
