import pytest
from einvoice_core.xmlparse import XMLParseError, safe_parse

def test_parses_wellformed_xml():
    root = safe_parse(b"<a><b>x</b></a>")
    assert root.tag == "a"

def test_malformed_xml_raises_with_position():
    with pytest.raises(XMLParseError) as exc:
        safe_parse(b"<a><b></a>")
    assert exc.value.line is not None

def test_doctype_rejected():
    payload = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "boom">]><a>&x;</a>'
    with pytest.raises(XMLParseError, match="DTD"):
        safe_parse(payload)

def test_xxe_rejected():
    payload = (b'<?xml version="1.0"?>'
               b'<!DOCTYPE a [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
               b"<a>&xxe;</a>")
    with pytest.raises(XMLParseError, match="DTD"):
        safe_parse(payload)

def test_not_xml_at_all():
    with pytest.raises(XMLParseError):
        safe_parse(b"hello world")
