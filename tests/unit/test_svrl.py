from einvoice_core.models import Severity
from einvoice_core.svrl import parse_svrl
from einvoice_core.xmlparse import safe_parse

SVRL = """<svrl:schematron-output xmlns:svrl="http://purl.oclc.org/dsdl/svrl">
  <svrl:failed-assert id="BR-02" flag="fatal"
      location="/Q{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice[1]">
    <svrl:text>An Invoice shall have an Invoice number (BT-1).</svrl:text>
  </svrl:failed-assert>
  <svrl:failed-assert id="UBL-DT-01" flag="warning" location="/nonsense()path">
    <svrl:text>Some warning text.</svrl:text>
  </svrl:failed-assert>
</svrl:schematron-output>"""

SOURCE = b"""<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">
<child/>
</Invoice>"""


def test_parses_findings():
    findings = parse_svrl(SVRL)
    assert len(findings) == 2
    br02 = findings[0]
    assert br02.rule_id == "BR-02"
    assert br02.severity is Severity.FATAL
    assert "BT-1" in br02.message
    assert br02.location.endswith("Invoice[1]")
    assert findings[1].severity is Severity.WARNING


def test_line_resolution_for_q_notation():
    findings = parse_svrl(SVRL, source_root=safe_parse(SOURCE))
    assert findings[0].line == 1        # the Invoice root element
    assert findings[1].line is None     # unresolvable location -> None, never crash


def test_empty_report_means_no_findings():
    empty = '<svrl:schematron-output xmlns:svrl="http://purl.oclc.org/dsdl/svrl"/>'
    assert parse_svrl(empty) == []


INFORMATION_SVRL = """<svrl:schematron-output xmlns:svrl="http://purl.oclc.org/dsdl/svrl">
  <svrl:failed-assert id="BR-DE-TMP-32" flag="information"
      location="/Q{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice[1]">
    <svrl:text>Some informational text.</svrl:text>
  </svrl:failed-assert>
</svrl:schematron-output>"""


def test_information_flag_is_non_blocking_warning():
    # ISO Schematron's "information" flag is non-blocking, matching the KoSIT oracle's
    # treatment of level="information" messages. Our two-level model groups it under
    # WARNING rather than FATAL.
    findings = parse_svrl(INFORMATION_SVRL)
    assert len(findings) == 1
    assert findings[0].severity is Severity.WARNING


MISSING_FLAG_SVRL = """<svrl:schematron-output xmlns:svrl="http://purl.oclc.org/dsdl/svrl">
  <svrl:failed-assert id="BR-02"
      location="/Q{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice[1]">
    <svrl:text>An Invoice shall have an Invoice number (BT-1).</svrl:text>
  </svrl:failed-assert>
</svrl:schematron-output>"""


def test_absent_flag_defaults_to_fatal():
    # Fail-closed: an absent/unrecognized flag must never be treated as non-blocking.
    findings = parse_svrl(MISSING_FLAG_SVRL)
    assert len(findings) == 1
    assert findings[0].severity is Severity.FATAL
