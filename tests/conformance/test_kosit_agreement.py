"""Conformance: our pipeline must agree with the official KoSIT validator
on the set of fatal Schematron rule IDs, for every corpus instance.

Discovery notes (see .superpowers/sdd/task-10-report.md for full detail):
the KoSIT validator does NOT embed raw SVRL in its report. It emits its own
"varl" report format (xmlns rep="http://www.xoev.de/de/validator/varl/1")
where each finding is a ``rep:message`` element with a ``code`` attribute
(the Schematron rule ID, e.g. "BR-CO-16") and a ``level`` attribute
("error" | "warning" | "information") giving the *effective* severity —
already reflecting any per-rule ``s:customLevel`` overrides from the
scenario config. We treat ``level="error"`` as fatal, matching the
oracle's own ACCEPTABLE/REJECTED acceptance decision.
"""
import shutil
import subprocess
from pathlib import Path

import pytest
from lxml import etree

from einvoice_core.models import Severity
from einvoice_core.pipeline import validate

REPO = Path(__file__).resolve().parents[2]
JAR = REPO / "tools" / "validator-1.6.2-standalone.jar"
CORPUS = REPO / "tests" / "corpus" / "instances"
REP_NS = "http://www.xoev.de/de/validator/varl/1"

pytestmark = pytest.mark.conformance


def _scenarios() -> Path:
    hits = list((REPO / "rules" / "vendor" / "kosit-config").rglob("scenarios.xml"))
    assert hits, "scenarios.xml not found in vendored config"
    return hits[0]


@pytest.fixture(scope="session")
def kosit_reports(tmp_path_factory) -> Path:
    assert JAR.is_file(), "run tools/get_kosit_validator.sh first"
    assert shutil.which("java"), "Java required for conformance run"
    out = tmp_path_factory.mktemp("kosit-out")
    scen = _scenarios()
    files = sorted(CORPUS.glob("*.xml"))
    proc = subprocess.run(
        ["java", "-jar", str(JAR), "-s", str(scen), "-r", str(scen.parent),
         "-o", str(out), *map(str, files)],
        check=False, capture_output=True, timeout=1800,
    )
    # The jar may legitimately exit non-zero when invoices are invalid, so
    # gate on "no reports produced" rather than on the return code alone.
    reports = list(out.glob("*-report.xml"))
    if not reports:
        pytest.fail(
            f"KoSIT oracle produced no reports (exit {proc.returncode}). "
            f"stderr tail:\n{proc.stderr.decode(errors='replace')[-2000:]}"
        )
    return out


def _oracle_fatal_ids(report_path: Path) -> set[str]:
    """Extract fatal rule IDs from a KoSIT varl report.

    XPath (in Clark notation): .//{http://www.xoev.de/de/validator/varl/1}message
    filtered to level="error"; rule ID lives in the `code` attribute (the
    `id` attribute is an internal report-step ID, e.g. "val-sch.1.1", not
    the Schematron rule ID).
    """
    tree = etree.parse(str(report_path))
    ids = set()
    for msg in tree.iter(f"{{{REP_NS}}}message"):
        if msg.get("level") == "error":
            code = msg.get("code")
            if code:
                ids.add(code)
    return ids


def _our_fatal_ids(xml_path: Path) -> set[str]:
    result = validate(xml_path.read_bytes())
    return {f.rule_id for f in result.findings
            if f.severity is Severity.FATAL and f.rule_id != "XSD"}


@pytest.mark.parametrize("xml_path", sorted(CORPUS.glob("*.xml")), ids=lambda p: p.name)
def test_fatal_rule_agreement(xml_path: Path, kosit_reports: Path):
    report_path = kosit_reports / f"{xml_path.stem}-report.xml"
    if not report_path.is_file():
        pytest.skip(f"oracle produced no report for {xml_path.name}")
    ours, theirs = _our_fatal_ids(xml_path), _oracle_fatal_ids(report_path)
    assert ours == theirs, (
        f"divergence on {xml_path.name}: only-ours={ours - theirs} only-oracle={theirs - ours}"
    )
