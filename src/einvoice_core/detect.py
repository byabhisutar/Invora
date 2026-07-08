from enum import StrEnum

from lxml import etree

from einvoice_core.models import Syntax

_NS_UBL_INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
_NS_UBL_CREDITNOTE = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
_NS_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
_NS_CII = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
_NS_RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"

_ROOT_TO_SYNTAX = {
    f"{{{_NS_UBL_INVOICE}}}Invoice": Syntax.UBL_INVOICE,
    f"{{{_NS_UBL_CREDITNOTE}}}CreditNote": Syntax.UBL_CREDIT_NOTE,
    f"{{{_NS_CII}}}CrossIndustryInvoice": Syntax.CII,
}


class InputKind(StrEnum):
    PDF = "pdf"
    XML = "xml"
    UNKNOWN = "unknown"


def detect_kind(data: bytes) -> InputKind:
    if data.startswith(b"%PDF-"):
        return InputKind.PDF
    head = data[:256].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"<"):
        return InputKind.XML
    return InputKind.UNKNOWN


def detect_syntax(root: etree._Element) -> Syntax | None:
    return _ROOT_TO_SYNTAX.get(root.tag)


def get_customization_id(root: etree._Element, syntax: Syntax) -> str | None:
    if syntax in (Syntax.UBL_INVOICE, Syntax.UBL_CREDIT_NOTE):
        el = root.find(f"{{{_NS_CBC}}}CustomizationID")
    else:
        el = root.find(
            f"{{{_NS_CII}}}ExchangedDocumentContext/"
            f"{{{_NS_RAM}}}GuidelineSpecifiedDocumentContextParameter/"
            f"{{{_NS_RAM}}}ID"
        )
    if el is None or el.text is None:
        return None
    return el.text.strip()


def is_xrechnung(customization_id: str | None) -> bool:
    return bool(customization_id) and "xrechnung" in customization_id.lower()
