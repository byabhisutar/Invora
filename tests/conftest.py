from pathlib import Path

import pytest
from lxml import etree

CORPUS = Path(__file__).parent / "corpus" / "instances"

_UBL_INVOICE_TAG = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice"
_CII_TAG = "{urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100}CrossIndustryInvoice"


def _first_with_root(tag: str) -> Path:
    for p in sorted(CORPUS.glob("*.xml")):
        try:
            if etree.parse(str(p)).getroot().tag == tag:
                return p
        except etree.XMLSyntaxError:
            continue
    raise RuntimeError(f"no corpus instance with root {tag} — check Task 2 corpus copy")


@pytest.fixture(scope="session")
def corpus_ubl_invoice_path() -> Path:
    return _first_with_root(_UBL_INVOICE_TAG)


@pytest.fixture(scope="session")
def corpus_cii_path() -> Path:
    return _first_with_root(_CII_TAG)
