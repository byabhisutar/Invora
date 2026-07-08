from einvoice_core.models import (
    Explanation, Finding, InvoiceMeta, Severity, Syntax, ValidationResult, Verdict,
)

def _finding(sev: Severity) -> Finding:
    return Finding(rule_id="BR-02", severity=sev, message="missing invoice number")

def test_counts():
    r = ValidationResult(
        verdict=Verdict.INVALID,
        meta=InvoiceMeta(source_format="xml", syntax=Syntax.UBL_INVOICE),
        findings=(_finding(Severity.FATAL), _finding(Severity.FATAL), _finding(Severity.WARNING)),
    )
    assert r.fatal_count == 2
    assert r.warning_count == 1

def test_enum_values_are_wire_format():
    assert Verdict.UNSUPPORTED_PROFILE.value == "unsupported_profile"
    assert Syntax.UBL_CREDIT_NOTE.value == "ubl-creditnote"
    assert Severity.FATAL.value == "fatal"

def test_finding_is_frozen_with_defaults():
    f = _finding(Severity.WARNING)
    assert f.location is None and f.line is None and f.explanation is None
