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


def test_privacy_page_discloses_full_waitlist_data_inventory(client):
    """The waitlist schema persists email, locale, source, and consent_at
    (see web/waitlist.py). The privacy page must disclose all four, not
    just email + timestamp -- otherwise it misstates what is stored."""
    en = client.get("/privacy").text
    assert "interface language" in en
    assert "signed up from" in en

    de = client.get("/de/privacy").text
    assert "Benutzeroberfläche" in de
    assert "Bereich der Seite" in de


def test_lang_cookie_set(client):
    r = client.get("/de/")
    assert r.cookies.get("lang") == "de"


def test_results_meta_labels_are_localized(client, corpus_ubl_invoice_path):
    # Both meta labels must come from the locale files, not hardcoded English.
    assert translate("de", "results.zugferd_profile_label") == "ZUGFeRD-Profil:"
    assert translate("en", "results.zugferd_profile_label") == "ZUGFeRD profile:"
    r = client.post("/validate", data={
        "xml_text": corpus_ubl_invoice_path.read_text(), "lang": "de", "xrechnung": "auto",
    })
    assert translate("de", "results.syntax_label") in r.text
    assert "ZUGFeRD profile:" not in r.text   # English label must not leak into /de/ results
