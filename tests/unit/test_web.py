import pytest
from fastapi.testclient import TestClient

from web.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:   # context manager triggers lifespan warmup
        yield c


def test_index_serves_form(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'action="/validate"' in r.text
    assert "<html" in r.text.lower()


def test_validate_xml_paste_html(client, corpus_ubl_invoice_path):
    r = client.post("/validate", data={
        "xml_text": corpus_ubl_invoice_path.read_text(), "lang": "en", "xrechnung": "auto",
    })
    assert r.status_code == 200
    assert "valid" in r.text.lower()


def test_validate_file_upload_json(client, corpus_ubl_invoice_path):
    r = client.post(
        "/validate",
        files={"file": ("invoice.xml", corpus_ubl_invoice_path.read_bytes(), "application/xml")},
        data={"lang": "en", "xrechnung": "auto"},
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "valid"
    assert body["meta"]["syntax"] == "ubl-invoice"
    assert body["counts"] == {"fatal": 0, "warning": body["counts"]["warning"]}


def test_validate_garbage_json_shows_explained_error(client):
    r = client.post("/validate", data={"xml_text": "garbage", "lang": "de", "xrechnung": "auto"},
                    headers={"Accept": "application/json"})
    body = r.json()
    assert body["verdict"] == "error"
    assert body["findings"][0]["rule_id"] == "UNKNOWN-FORMAT"
    assert body["findings"][0]["explanation"]["title"]  # localized explanation present


def test_empty_submission_is_friendly(client):
    r = client.post("/validate", data={"lang": "en", "xrechnung": "auto"})
    assert r.status_code == 200
    assert "UNKNOWN-FORMAT" in r.text or "e-invoice" in r.text


def test_oversize_upload_is_explained_not_413(client):
    r = client.post("/validate",
                    files={"file": ("big.xml", b"x" * (10 * 1024 * 1024 + 1), "application/xml")},
                    data={"lang": "en", "xrechnung": "auto"},
                    headers={"Accept": "application/json"})
    assert r.status_code == 200
    assert r.json()["findings"][0]["rule_id"] == "SIZE-LIMIT"


def test_empty_file_part_falls_back_to_pasted_xml(client, corpus_ubl_invoice_path):
    """Real browsers submit an empty `file` part even when the user only pasted
    XML into the textarea. The pasted xml_text must win over an empty upload."""
    r = client.post(
        "/validate",
        files={"file": ("", b"", "application/octet-stream")},
        data={"xml_text": corpus_ubl_invoice_path.read_text(), "lang": "en", "xrechnung": "auto"},
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "valid"
    assert body["meta"]["syntax"] == "ubl-invoice"
