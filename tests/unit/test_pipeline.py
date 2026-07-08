import io
from copy import deepcopy

import pikepdf
from lxml import etree

from einvoice_core.models import Severity, Syntax, Verdict
from einvoice_core.pipeline import validate

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"


def _pdf_with(xml: bytes, name: str = "factur-x.xml") -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.attachments[name] = pikepdf.AttachedFileSpec(pdf, xml, filename=name)
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def _mutate_drop(path: str, ns: str, source: bytes) -> bytes:
    root = deepcopy(etree.fromstring(source))
    el = root.find(f"{{{ns}}}{path}")
    assert el is not None
    root.remove(el)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def test_valid_corpus_ubl_is_valid(corpus_ubl_invoice_path):
    result = validate(corpus_ubl_invoice_path.read_bytes())
    assert result.verdict is Verdict.VALID
    assert result.meta.syntax is Syntax.UBL_INVOICE
    assert result.meta.xrechnung is True          # corpus instances declare XRechnung
    assert result.fatal_count == 0


def test_broken_invoice_is_invalid_with_explained_br02(corpus_ubl_invoice_path):
    root = deepcopy(etree.fromstring(corpus_ubl_invoice_path.read_bytes()))
    el = root.find(f"{{{_CBC}}}ID")
    assert el is not None
    el.text = ""
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8")

    result = validate(data, lang="de")
    assert result.verdict is Verdict.INVALID
    br02 = [f for f in result.findings if f.rule_id == "BR-02"]
    assert br02 and br02[0].severity is Severity.FATAL
    assert br02[0].explanation is not None
    assert "Rechnungsnummer" in br02[0].explanation.title


def test_schema_invalid_stops_at_xsd(corpus_ubl_invoice_path):
    data = _mutate_drop("ID", _CBC, corpus_ubl_invoice_path.read_bytes())  # cbc:ID is minOccurs=1 -> XSD-invalid
    result = validate(data)
    assert result.verdict is Verdict.INVALID
    assert {f.rule_id for f in result.findings} == {"XSD"}   # only XSD findings, no Schematron ran


def test_xrechnung_layer_can_be_disabled(corpus_ubl_invoice_path):
    data = _mutate_drop("BuyerReference", _CBC, corpus_ubl_invoice_path.read_bytes())
    with_layer = validate(data)                    # auto-detect -> XRechnung on
    without = validate(data, xrechnung=False)      # EN 16931 core only
    assert "BR-DE-15" in {f.rule_id for f in with_layer.findings}
    assert "BR-DE-15" not in {f.rule_id for f in without.findings}


def test_zugferd_pdf_roundtrip(corpus_cii_path):
    result = validate(_pdf_with(corpus_cii_path.read_bytes()))
    assert result.meta.source_format == "pdf"
    assert result.meta.syntax is Syntax.CII
    assert result.verdict in (Verdict.VALID, Verdict.INVALID)


def test_minimum_profile_pdf_is_unsupported():
    minimum_cii = b"""<rsm:CrossIndustryInvoice
      xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
      xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
      <rsm:ExchangedDocumentContext>
        <ram:GuidelineSpecifiedDocumentContextParameter>
          <ram:ID>urn:factur-x.eu:1p0:minimum</ram:ID>
        </ram:GuidelineSpecifiedDocumentContextParameter>
      </rsm:ExchangedDocumentContext>
    </rsm:CrossIndustryInvoice>"""
    result = validate(_pdf_with(minimum_cii))
    assert result.verdict is Verdict.UNSUPPORTED_PROFILE
    assert result.meta.zugferd_profile == "MINIMUM"
    assert result.findings[0].rule_id == "PROFILE-NOT-EN16931"
    assert result.findings[0].explanation is not None


def test_plain_pdf_is_error():
    pdf = pikepdf.new()
    pdf.add_blank_page()
    buf = io.BytesIO()
    pdf.save(buf)
    result = validate(buf.getvalue())
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "PDF-NO-XML"


def test_garbage_is_error():
    result = validate(b"not an invoice at all")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "UNKNOWN-FORMAT"


def test_oversize_is_error():
    result = validate(b"x" * 100, max_bytes=10)
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "SIZE-LIMIT"


def test_malformed_xml_is_error():
    result = validate(b"<Invoice><unclosed>")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "PARSE"


def test_non_invoice_xml_is_error():
    result = validate(b"<html><body>hi</body></html>")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "UNKNOWN-FORMAT"


def test_engine_failure_is_error_not_exception(corpus_ubl_invoice_path, monkeypatch):
    import einvoice_core.pipeline as pipeline

    def boom(xml, xslt_path):
        raise RuntimeError("saxon exploded: SECRET-CONTENT")

    monkeypatch.setattr(pipeline, "_run_schematron", boom)
    result = validate(corpus_ubl_invoice_path.read_bytes())
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "ENGINE-ERROR"
    assert result.findings[0].explanation is not None
    assert "SECRET-CONTENT" not in result.findings[0].message   # no exception text leaks to users


def test_svrl_parse_failure_is_error_not_exception(corpus_ubl_invoice_path, monkeypatch):
    import einvoice_core.pipeline as pipeline

    def boom(svrl, source_root=None):
        raise pipeline.XMLParseError("SVRL too large")

    monkeypatch.setattr(pipeline, "parse_svrl", boom)
    result = validate(corpus_ubl_invoice_path.read_bytes())
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "ENGINE-ERROR"
