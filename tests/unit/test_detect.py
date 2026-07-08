from einvoice_core.detect import (
    InputKind, detect_kind, detect_syntax, get_customization_id, is_xrechnung,
)
from einvoice_core.models import Syntax
from einvoice_core.xmlparse import safe_parse

UBL_INVOICE = b"""<Invoice
  xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</cbc:CustomizationID>
</Invoice>"""

UBL_CREDITNOTE = b"""<CreditNote
  xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"/>"""

CII = b"""<rsm:CrossIndustryInvoice
  xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter>
      <ram:ID>urn:cen.eu:en16931:2017</ram:ID>
    </ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
</rsm:CrossIndustryInvoice>"""


def test_detect_kind():
    assert detect_kind(b"%PDF-1.7 rest") is InputKind.PDF
    assert detect_kind(b'<?xml version="1.0"?><a/>') is InputKind.XML
    assert detect_kind(b"  \n<a/>") is InputKind.XML
    assert detect_kind(b"\xef\xbb\xbf<a/>") is InputKind.XML  # UTF-8 BOM
    assert detect_kind(b"hello") is InputKind.UNKNOWN
    assert detect_kind(b"") is InputKind.UNKNOWN


def test_detect_syntax():
    assert detect_syntax(safe_parse(UBL_INVOICE)) is Syntax.UBL_INVOICE
    assert detect_syntax(safe_parse(UBL_CREDITNOTE)) is Syntax.UBL_CREDIT_NOTE
    assert detect_syntax(safe_parse(CII)) is Syntax.CII
    assert detect_syntax(safe_parse(b"<other/>")) is None


def test_customization_id_ubl():
    cid = get_customization_id(safe_parse(UBL_INVOICE), Syntax.UBL_INVOICE)
    assert cid is not None and "xrechnung_3.0" in cid


def test_customization_id_cii():
    cid = get_customization_id(safe_parse(CII), Syntax.CII)
    assert cid == "urn:cen.eu:en16931:2017"


def test_customization_id_absent():
    assert get_customization_id(safe_parse(UBL_CREDITNOTE), Syntax.UBL_CREDIT_NOTE) is None


def test_is_xrechnung():
    assert is_xrechnung("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0")
    assert not is_xrechnung("urn:cen.eu:en16931:2017")
    assert not is_xrechnung(None)
