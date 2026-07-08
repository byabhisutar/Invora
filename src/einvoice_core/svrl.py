import re

from lxml import etree

from einvoice_core.models import Finding, Severity
from einvoice_core.xmlparse import safe_parse

_SVRL_NS = "http://purl.oclc.org/dsdl/svrl"
_FAIL_TAGS = (f"{{{_SVRL_NS}}}failed-assert", f"{{{_SVRL_NS}}}successful-report")
_TEXT_TAG = f"{{{_SVRL_NS}}}text"

# Steps like  Q{namespace}local[3]  produced by Saxon's SVRL locations.
_Q_STEP = re.compile(r"Q\{(?P<ns>[^}]*)\}(?P<local>[^/\[]+)(?:\[(?P<idx>\d+)\])?")


def _resolve_line(source_root: etree._Element, location: str) -> int | None:
    steps = _Q_STEP.findall(location)
    if not steps:
        return None
    ns, local, _ = steps[0]
    if source_root.tag != f"{{{ns}}}{local}":
        return None
    node = source_root
    for ns, local, idx in steps[1:]:
        children = [c for c in node if c.tag == f"{{{ns}}}{local}"]
        i = int(idx) - 1 if idx else 0
        if i >= len(children):
            return None
        node = children[i]
    return node.sourceline


def parse_svrl(svrl_xml: str, source_root: etree._Element | None = None) -> list[Finding]:
    report = safe_parse(svrl_xml.encode("utf-8"))
    findings: list[Finding] = []
    for el in report.iter(*_FAIL_TAGS):
        text_el = el.find(_TEXT_TAG)
        message = "".join(text_el.itertext()).strip() if text_el is not None else ""
        location = el.get("location")
        line = None
        if location and source_root is not None:
            line = _resolve_line(source_root, location)
        # ISO Schematron defines three flag levels: "fatal", "warning", "information".
        # Our Severity model is deliberately two-level (FATAL/WARNING only), so
        # "information" is grouped under WARNING: it's non-blocking, matching the
        # official KoSIT validator's treatment (report level="information" is not
        # counted toward its ACCEPTABLE/REJECTED decision). Anything else — including
        # "fatal", an absent flag, or an unrecognized value — stays FATAL (fail-closed).
        flag = el.get("flag")
        severity = Severity.WARNING if flag in ("warning", "information") else Severity.FATAL
        findings.append(
            Finding(
                rule_id=el.get("id", "UNKNOWN-RULE"),
                severity=severity,
                message=message,
                location=location,
                line=line,
            )
        )
    return findings
