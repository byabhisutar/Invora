import io

import pikepdf
import pytest

from einvoice_core.extract import (
    KNOWN_ATTACHMENT_NAMES, PdfExtractionError, detect_zugferd_profile, extract_xml,
)


def _pdf_with_attachment(name: str | None, content: bytes = b"<x/>") -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if name is not None:
        pdf.attachments[name] = pikepdf.AttachedFileSpec(pdf, content, filename=name)
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def test_extracts_facturx_attachment(corpus_cii_path):
    xml = corpus_cii_path.read_bytes()
    data, name = extract_xml(_pdf_with_attachment("factur-x.xml", xml))
    assert name == "factur-x.xml"
    assert data == xml


def test_attachment_name_is_case_insensitive():
    _, name = extract_xml(_pdf_with_attachment("Factur-X.xml"))
    assert name == "Factur-X.xml"


def test_plain_pdf_raises_no_xml():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(_pdf_with_attachment(None))
    assert exc.value.reason == "PDF-NO-XML"


def test_unrelated_attachment_raises_no_xml():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(_pdf_with_attachment("notes.txt"))
    assert exc.value.reason == "PDF-NO-XML"


def test_garbage_bytes_raise_corrupt():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(b"%PDF-1.7 then garbage")
    assert exc.value.reason == "PDF-CORRUPT"


def test_encrypted_pdf_raises_encrypted():
    pdf = pikepdf.new()
    pdf.add_blank_page()
    buf = io.BytesIO()
    pdf.save(buf, encryption=pikepdf.Encryption(owner="o", user="u"))
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(buf.getvalue())
    assert exc.value.reason == "PDF-ENCRYPTED"


@pytest.mark.parametrize("urn,profile", [
    ("urn:factur-x.eu:1p0:minimum", "MINIMUM"),
    ("urn:factur-x.eu:1p0:basicwl", "BASIC-WL"),
    ("urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic", "BASIC"),
    ("urn:cen.eu:en16931:2017", "EN16931"),
    ("urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended", "EXTENDED"),
    ("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0", "XRECHNUNG"),
    (None, "UNKNOWN"),
    ("urn:something:else", "UNKNOWN"),
])
def test_profile_detection(urn, profile):
    assert detect_zugferd_profile(urn) == profile
