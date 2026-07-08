from copy import deepcopy

from lxml import etree

from einvoice_core.models import Severity
from einvoice_core.rules_registry import load_manifest
from einvoice_core.xsd import validate_xsd


def test_corpus_ubl_invoice_is_schema_valid(corpus_ubl_invoice_path):
    root = etree.parse(str(corpus_ubl_invoice_path)).getroot()
    findings = validate_xsd(root, load_manifest()["ubl-invoice"].xsd)
    assert findings == []


def test_corpus_cii_is_schema_valid(corpus_cii_path):
    root = etree.parse(str(corpus_cii_path)).getroot()
    findings = validate_xsd(root, load_manifest()["cii"].xsd)
    assert findings == []


def test_bogus_element_fails_schema(corpus_ubl_invoice_path):
    root = deepcopy(etree.parse(str(corpus_ubl_invoice_path)).getroot())
    bogus = etree.SubElement(
        root, "{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}Bogus"
    )
    bogus.text = "nope"
    root = etree.fromstring(etree.tostring(root))
    findings = validate_xsd(root, load_manifest()["ubl-invoice"].xsd)
    assert findings, "expected schema errors"
    f = findings[0]
    assert f.rule_id == "XSD"
    assert f.severity is Severity.FATAL
    assert f.line is not None
