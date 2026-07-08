from copy import deepcopy
from pathlib import Path

import pytest
from lxml import etree

from einvoice_core.models import Severity
from einvoice_core.rules_registry import load_manifest
from einvoice_core.schematron import get_runner
from einvoice_core.svrl import parse_svrl

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"


def _fatal_ids(findings):
    return {f.rule_id for f in findings if f.severity is Severity.FATAL}


def test_valid_corpus_instance_has_no_fatal_en16931_failures(corpus_ubl_invoice_path):
    res = load_manifest()["ubl-invoice"]
    svrl = get_runner().run(corpus_ubl_invoice_path.read_bytes(), res.en16931)
    assert _fatal_ids(parse_svrl(svrl)) == set()


def test_removing_invoice_number_triggers_br02(corpus_ubl_invoice_path):
    tree = etree.parse(str(corpus_ubl_invoice_path))
    root = deepcopy(tree.getroot())
    id_el = root.find(f"{{{_CBC}}}ID")
    assert id_el is not None, "corpus instance must have BT-1"
    root.remove(id_el)
    mutated = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    res = load_manifest()["ubl-invoice"]
    svrl = get_runner().run(mutated, res.en16931)
    assert "BR-02" in _fatal_ids(parse_svrl(svrl))


def test_removing_buyer_reference_triggers_br_de_15(corpus_ubl_invoice_path):
    # BR-DE-15: XRechnung requires BT-10 Buyer reference (Leitweg-ID).
    tree = etree.parse(str(corpus_ubl_invoice_path))
    root = deepcopy(tree.getroot())
    br = root.find(f"{{{_CBC}}}BuyerReference")
    assert br is not None, "corpus instance must have BT-10"
    root.remove(br)
    mutated = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    res = load_manifest()["ubl-invoice"]
    svrl = get_runner().run(mutated, res.xrechnung)
    assert "BR-DE-15" in _fatal_ids(parse_svrl(svrl))


def test_compiled_stylesheet_is_cached(corpus_ubl_invoice_path):
    runner = get_runner()
    res = load_manifest()["ubl-invoice"]
    runner.run(corpus_ubl_invoice_path.read_bytes(), res.en16931)
    assert str(res.en16931) in runner._compiled


def test_busy_runner_lock_raises_instead_of_hanging(monkeypatch):
    import einvoice_core.schematron as schematron

    runner = schematron.get_runner()
    monkeypatch.setattr(schematron, "LOCK_TIMEOUT_S", 0.05)
    runner._lock.acquire()
    try:
        with pytest.raises(RuntimeError, match="busy"):
            runner.run(b"<x/>", Path("/nonexistent.xsl"))
    finally:
        runner._lock.release()
