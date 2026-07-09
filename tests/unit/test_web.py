import pytest
import starlette.formparsers
from fastapi.testclient import TestClient

from web.limits import BODY_CAP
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


def test_unnamed_file_part_with_bytes_is_validated(client, corpus_ubl_invoice_path):
    """RFC 7578 allows filename="" on a part that still carries real bytes.
    Starlette parses this as an UploadFile (empty filename, non-empty data),
    so the upload's bytes must be validated, not discarded in favor of the
    (empty) pasted xml_text -- see Finding 2."""
    boundary = "testboundary123"
    xml = corpus_ubl_invoice_path.read_bytes()
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename=""\r\n'
        f'Content-Type: application/xml\r\n\r\n'.encode() + xml +
        f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="lang"\r\n\r\nen'
        f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="xrechnung"\r\n\r\nauto'
        f'\r\n--{boundary}--\r\n'.encode()
    )
    r = client.post("/validate", content=body,
                    headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                             "Accept": "application/json"})
    assert r.status_code == 200
    assert r.json()["verdict"] == "valid"     # the upload's bytes were validated, not discarded


def test_pasted_invoice_over_1mib_multipart_part_is_validated(client, corpus_ubl_invoice_path):
    """Starlette's multipart parser enforces a SEPARATE 1 MiB max_part_size
    limit on non-file parts (independent of spool_max_size, which only
    governs file parts -- see Finding 1's test above). Real browsers submit
    the /validate form as multipart, so the pasted-XML `xml_text` textarea
    is itself a non-file part. Real XRechnung XML with base64-embedded
    attachments routinely exceeds 1 MiB, so a paste between 1 MiB and our
    10 MiB product cap must still get an explained validation result, not
    Starlette's bare 400 "Part exceeded maximum size of 1024KB." (httpx's
    `data=` posts go out as urlencoded, not multipart, which is why no
    existing test using `data=` catches this -- this test builds a raw
    multipart body, as the tests above do, to actually exercise it)."""
    xml = corpus_ubl_invoice_path.read_bytes()
    first_newline = xml.index(b"\n")
    padding = b"<!-- " + b"x" * 1_200_000 + b" -->\n"
    padded_xml = xml[: first_newline + 1] + padding + xml[first_newline + 1 :]
    assert len(padded_xml) > 1024 * 1024  # must exceed max_part_size's default, not just parse

    boundary = "testboundary456"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="xml_text"\r\n\r\n'.encode()
        + padded_xml
        + f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="lang"\r\n\r\nen'
        f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="xrechnung"\r\n\r\nauto'
        f'\r\n--{boundary}--\r\n'.encode()
    )
    r = client.post(
        "/validate",
        content=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
    )
    assert r.status_code == 200
    assert r.json()["verdict"] in ("valid", "invalid")  # a real result, not a bare 400


def test_accept_header_is_case_insensitive(client):
    r = client.post("/validate", data={"xml_text": "garbage", "lang": "en", "xrechnung": "auto"},
                    headers={"Accept": "Application/JSON"})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "error"


def test_beyond_body_cap_upload_is_explained_not_413_json(client):
    r = client.post(
        "/validate",
        files={"file": ("huge.xml", b"x" * (BODY_CAP + 1024), "application/xml")},
        data={"lang": "en", "xrechnung": "auto"},
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 200
    assert r.json()["findings"][0]["rule_id"] == "SIZE-LIMIT"


def test_beyond_body_cap_upload_is_explained_not_413_html(client):
    r = client.post(
        "/validate",
        files={"file": ("huge.xml", b"x" * (BODY_CAP + 1024), "application/xml")},
        data={"lang": "en", "xrechnung": "auto"},
    )
    assert r.status_code == 200
    assert "SIZE-LIMIT" in r.text


def test_multipart_upload_never_spools_to_disk(client, monkeypatch):
    """Finding 1: an upload over Starlette's default 1 MiB spool threshold
    must stay in RAM -- BodySizeCapMiddleware caps the body well below the
    raised spool_max_size, so SpooledTemporaryFile.rollover (the disk-write
    trigger) must never fire."""
    def _fail_rollover(self):
        raise AssertionError("spooled to disk")

    monkeypatch.setattr(starlette.formparsers.SpooledTemporaryFile, "rollover", _fail_rollover)

    payload = b"<!-- " + b"x" * (2 * 1024 * 1024) + b" -->"
    r = client.post(
        "/validate",
        files={"file": ("big.xml", payload, "application/xml")},
        data={"lang": "en", "xrechnung": "auto"},
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 200
