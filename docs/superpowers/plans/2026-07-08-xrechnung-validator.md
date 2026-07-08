# XRechnung/ZUGFeRD Free Validator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A free web validator for XRechnung XML (UBL + CII) and ZUGFeRD/Factur-X PDFs that runs the official EN 16931 + KoSIT rules, explains failures in plain English/German, and captures API-waitlist emails.

**Architecture:** Pure validation library (`src/einvoice_core/`, bytes in → `ValidationResult` out, no web deps) under a thin FastAPI + Jinja2 server-rendered web app (`src/web/`). Official rule artefacts are vendored and version-pinned in `rules/`; the official KoSIT Java validator runs in CI only, as a conformance oracle over the official test corpus.

**Tech Stack:** Python 3.13, uv, saxonche (SaxonC-HE, XSLT 3.0), lxml (XSD + parsing), pikepdf (PDF extraction), FastAPI + Jinja2 + uvicorn, PyYAML, SQLite (stdlib), pytest + httpx.

**Spec:** `docs/superpowers/specs/2026-07-08-xrechnung-validator-design.md` — read it first.

## Global Constraints

- Python `>=3.13`; dependency manager is `uv` (installed: uv 0.9.26, Python 3.13.7).
- `saxonche==13.0.0` pinned exactly (official Schematron uses XPath 2.0; lxml cannot run it).
- Vendored artefact pins (never fetched at runtime): KoSIT XRechnung 3.0.2 configuration release `v2026-01-31`; KoSIT test suite release `v2026-01-31`; KoSIT validator `1.6.2` (dev-only tool, gitignored, downloaded on demand).
- **Stateless:** invoice bytes never touch disk or logs. No exception messages containing invoice content. Only persistent store: waitlist SQLite DB.
- Input hard cap: `10 * 1024 * 1024` bytes (10 MB). Schematron transforms time-boxed at 20 seconds.
- Hostile-input posture: XML parsed with DTD/external entities disabled; inputs with `<!DOCTYPE` rejected outright.
- i18n: English at `/`, German at `/de/`, `hreflang` paired. Only cookie: language preference. No analytics.
- Core library (`einvoice_core`) must not import FastAPI/Jinja/anything from `src/web/`.
- TDD for every feature task: failing test → minimal code → pass → commit.
- Pseudo rule IDs for non-Schematron findings (used by explanations + JSON API, exact strings): `XSD`, `PARSE`, `PDF-NO-XML`, `PDF-ENCRYPTED`, `PDF-CORRUPT`, `SIZE-LIMIT`, `UNKNOWN-FORMAT`, `PROFILE-NOT-EN16931`, `TIMEOUT`.
- Verdict semantics (exact): `valid` = no fatal findings; `invalid` = ≥1 fatal finding (XSD or Schematron); `unsupported_profile` = ZUGFeRD MINIMUM/BASIC-WL detected (no Schematron run); `error` = input could not be processed at all.

## File Map (who owns what)

| Path | Responsibility |
|---|---|
| `pyproject.toml`, `.gitignore`, `Makefile` | Project scaffold (Task 1) |
| `rules/vendor/kosit-config/` | Unzipped official KoSIT configuration (Task 2) |
| `rules/manifest.yaml`, `rules/VERSIONS.md` | Hand-written map syntax→XSD/XSLT paths; pins + update procedure (Task 2) |
| `rules/explanations/*.yaml` | Curated rule explanations EN/DE (Tasks 7, 14) |
| `src/einvoice_core/models.py` | Dataclasses/enums shared by everything (Task 3) |
| `src/einvoice_core/xmlparse.py` | Hardened XML parsing (Task 3) |
| `src/einvoice_core/rules_registry.py` | Loads `rules/manifest.yaml` (Task 2) |
| `src/einvoice_core/detect.py` | PDF/UBL/CII sniffing, CustomizationID, XRechnung detection (Task 4) |
| `src/einvoice_core/xsd.py` | XSD validation → Findings (Task 5) |
| `src/einvoice_core/schematron.py` | Saxon runner, compiled-XSLT cache (Task 6) |
| `src/einvoice_core/svrl.py` | SVRL report → Findings, line resolution (Task 6) |
| `src/einvoice_core/explain.py` | Rule ID → localized Explanation (Task 7) |
| `src/einvoice_core/extract.py` | ZUGFeRD PDF → embedded XML + profile (Task 8) |
| `src/einvoice_core/pipeline.py` | Orchestration: `validate(bytes) -> ValidationResult` (Task 9) |
| `tests/conformance/` | KoSIT-oracle harness, pytest marker `conformance` (Task 10) |
| `src/web/main.py`, `src/web/routes.py` | FastAPI app factory + routes (Task 11) |
| `src/web/templates/`, `src/web/static/` | Jinja templates + CSS (Tasks 11, 12) |
| `src/web/i18n.py`, `src/web/locales/{en,de}.yaml` | Translation tables (Task 12) |
| `src/web/waitlist.py` | SQLite waitlist store (Task 13) |
| `deploy/Dockerfile`, `README.md` | Container + docs + final verification (Task 15) |

---

### Task 1: Project scaffold + saxonche spike

The spec's designated first spike: prove SaxonC-HE executes XSLT on this machine before building anything on it.

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `Makefile`, `src/einvoice_core/__init__.py`, `src/web/__init__.py`, `tests/unit/test_saxon_smoke.py`

**Interfaces:**
- Consumes: nothing (first task).
- Produces: installable project; `uv run pytest` works; packages `einvoice_core` and `web` importable.

- [ ] **Step 1: Write `.gitignore`**

```gitignore
.venv/
__pycache__/
*.pyc
.pytest_cache/
tools/*.jar
data/
dist/
*.egg-info/
```

- [ ] **Step 2: Write `pyproject.toml`**

```toml
[project]
name = "einvoice-validator"
version = "0.1.0"
description = "XRechnung/ZUGFeRD validator - official EN 16931 + KoSIT rules with plain-language explanations"
requires-python = ">=3.13"
dependencies = [
    "saxonche==13.0.0",
    "lxml>=5.0",
    "pikepdf>=9.0",
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "jinja2>=3.1",
    "python-multipart>=0.0.9",
    "pyyaml>=6.0",
]

[dependency-groups]
dev = ["pytest>=8.0", "httpx>=0.27"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/einvoice_core", "src/web"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = ["conformance: slow CI-only cross-check against the official KoSIT Java validator"]
addopts = "-m 'not conformance'"
```

- [ ] **Step 3: Write `Makefile`**

```makefile
.PHONY: test conformance run

test:
	uv run pytest

conformance:
	uv run pytest -m conformance

run:
	uv run uvicorn web.main:app --reload --port 8000
```

- [ ] **Step 4: Create package roots and sync**

```bash
mkdir -p src/einvoice_core src/web tests/unit
touch src/einvoice_core/__init__.py src/web/__init__.py
uv sync
```

Expected: `uv sync` resolves and installs saxonche 13.0.0 (manylinux_2_24_x86_64 cp313 wheel), lxml, pikepdf, fastapi, pytest.

- [ ] **Step 5: Write the spike test `tests/unit/test_saxon_smoke.py`**

This is a tech probe, not TDD — it validates the external dependency works at all. It stays in the suite as a canary.

```python
"""Smoke test: SaxonC-HE must compile and run an XSLT 2.0 stylesheet."""
from saxonche import PySaxonProcessor

XSLT = """<xsl:stylesheet version="2.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="/">
    <out><xsl:value-of select="upper-case(/doc/msg)"/></out>
  </xsl:template>
</xsl:stylesheet>"""

def test_saxon_runs_xslt2():
    with PySaxonProcessor(license=False) as proc:
        xslt_proc = proc.new_xslt30_processor()
        exe = xslt_proc.compile_stylesheet(stylesheet_text=XSLT)
        node = proc.parse_xml(xml_text="<doc><msg>hello</msg></doc>")
        result = exe.transform_to_string(xdm_node=node)
        assert "HELLO" in result
```

Note: `upper-case()` is an XPath 2.0 function — if this passes, Saxon is genuinely running XSLT 2.0+, which lxml could not.

- [ ] **Step 6: Run it**

Run: `uv run pytest tests/unit/test_saxon_smoke.py -v`
Expected: PASS. If the saxonche API differs (kwarg names changed between versions), adapt the test to the installed 13.0.0 API — check `python -c "from saxonche import PySaxonProcessor; help(PySaxonProcessor)"` — and record the working invocation; Task 6 reuses this exact pattern.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat: project scaffold + saxonche XSLT 2.0 spike"
```

---

### Task 2: Vendor official artefacts + manifest + corpus

**Files:**
- Create: `rules/vendor/kosit-config/` (unzipped official config), `rules/manifest.yaml`, `rules/VERSIONS.md`, `tools/get_kosit_validator.sh`, `src/einvoice_core/rules_registry.py`, `tests/corpus/instances/` (official test suite XMLs), `tests/unit/test_rules_registry.py`

**Interfaces:**
- Consumes: nothing from code.
- Produces: `rules_registry.load_manifest() -> dict[str, ScenarioResources]` with keys exactly `"ubl-invoice"`, `"ubl-creditnote"`, `"cii"`; `ScenarioResources` is a frozen dataclass with fields `xsd: Path`, `en16931: Path`, `xrechnung: Path` (absolute paths, verified to exist). Also `rules_registry.RULES_DIR: Path` (repo `rules/` dir). Corpus XMLs live in `tests/corpus/instances/`.

- [ ] **Step 1: Download and unzip the official artefacts (pinned URLs)**

```bash
mkdir -p rules/vendor tools tests/corpus
curl -fL -o /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/kosit-config.zip \
  https://github.com/itplr-kosit/validator-configuration-xrechnung/releases/download/v2026-01-31/xrechnung-3.0.2-validator-configuration-2026-01-31.zip
curl -fL -o /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/testsuite.zip \
  https://github.com/itplr-kosit/xrechnung-testsuite/releases/download/v2026-01-31/xrechnung-3.0.2-testsuite-2026-01-31.zip
unzip -o /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/kosit-config.zip -d rules/vendor/kosit-config
unzip -o /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/testsuite.zip -d /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/testsuite
```

- [ ] **Step 2: Inspect the layout and copy corpus instances**

```bash
find rules/vendor/kosit-config -name "*.xsl" | sort
find rules/vendor/kosit-config -name "*Invoice*.xsd" -o -name "*CrossIndustry*.xsd" | sort
find /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/testsuite -name "*.xml" -path "*instance*" | head -20
mkdir -p tests/corpus/instances
find /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/testsuite -name "*.xml" -path "*instance*" -exec cp {} tests/corpus/instances/ \;
ls tests/corpus/instances | wc -l
```

Expected: XSL files for both the EN 16931 layer and the XRechnung layer, for UBL and CII (typical names contain `EN16931-UBL-validation`, `EN16931-CII-validation`, `XRechnung-UBL-validation`, `XRechnung-CII-validation`); UBL 2.1 and CII D16B XSDs; ≥20 corpus instances copied (mix of `*ubl*.xml` and `*uncefact*`/`*cii*` names). **This is a discovery step:** the exact inner paths/names come from what you find, and they feed `manifest.yaml` in Step 4.

- [ ] **Step 3: Write `tools/get_kosit_validator.sh`** (dev-only oracle, gitignored jar)

```bash
#!/usr/bin/env bash
# Downloads the official KoSIT validator (CI conformance oracle). Not a runtime dependency.
set -euo pipefail
JAR="tools/validator-1.6.2-standalone.jar"
[ -f "$JAR" ] && { echo "already present: $JAR"; exit 0; }
curl -fL -o "$JAR" \
  https://github.com/itplr-kosit/validator/releases/download/v1.6.2/validator-1.6.2-standalone.jar
echo "downloaded: $JAR"
```

```bash
chmod +x tools/get_kosit_validator.sh
```

- [ ] **Step 4: Write `rules/manifest.yaml` with the REAL paths found in Step 2**

Shape (paths relative to `rules/` — replace every value with an actual discovered path; do not commit a path you have not verified exists):

```yaml
ubl-invoice:
  xsd: vendor/kosit-config/<discovered>/UBL-Invoice-2.1.xsd
  en16931: vendor/kosit-config/<discovered>/EN16931-UBL-validation.xsl
  xrechnung: vendor/kosit-config/<discovered>/XRechnung-UBL-validation.xsl
ubl-creditnote:
  xsd: vendor/kosit-config/<discovered>/UBL-CreditNote-2.1.xsd
  en16931: vendor/kosit-config/<discovered>/EN16931-UBL-validation.xsl
  xrechnung: vendor/kosit-config/<discovered>/XRechnung-UBL-validation.xsl
cii:
  xsd: vendor/kosit-config/<discovered>/CrossIndustryInvoice_100pD16B.xsd
  en16931: vendor/kosit-config/<discovered>/EN16931-CII-validation.xsl
  xrechnung: vendor/kosit-config/<discovered>/XRechnung-CII-validation.xsl
```

- [ ] **Step 5: Write `rules/VERSIONS.md`**

```markdown
# Vendored rule artefacts — pins & update procedure

| Artefact | Version | Source release |
|---|---|---|
| KoSIT XRechnung validator configuration | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/validator-configuration-xrechnung `v2026-01-31` |
| KoSIT test suite (tests/corpus/instances) | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/xrechnung-testsuite `v2026-01-31` |
| KoSIT validator (CI oracle, tools/, gitignored) | 1.6.2 | itplr-kosit/validator `v1.6.2` |

The KoSIT configuration bundles the EN 16931 Schematron-XSLTs, so the EN 16931
and XRechnung rule layers are guaranteed version-consistent.

## Update procedure (KoSIT publishes ~twice a year)
1. Download the new configuration + test suite releases; replace
   `rules/vendor/kosit-config/` and `tests/corpus/instances/` wholesale.
2. Update `rules/manifest.yaml` paths if the layout moved.
3. Update the pins in this file and in the conformance harness jar version.
4. Run `make test && make conformance` — rule-level agreement with the
   official validator is the merge gate.
```

- [ ] **Step 6: Write the failing test `tests/unit/test_rules_registry.py`**

```python
from pathlib import Path
from einvoice_core.rules_registry import RULES_DIR, ScenarioResources, load_manifest

def test_manifest_has_all_scenarios():
    manifest = load_manifest()
    assert set(manifest) == {"ubl-invoice", "ubl-creditnote", "cii"}

def test_all_manifest_paths_exist():
    for name, res in load_manifest().items():
        assert isinstance(res, ScenarioResources)
        for p in (res.xsd, res.en16931, res.xrechnung):
            assert p.is_absolute(), f"{name}: {p} not absolute"
            assert p.is_file(), f"{name}: missing {p}"

def test_rules_dir_points_at_repo_rules():
    assert (RULES_DIR / "manifest.yaml").is_file()
```

- [ ] **Step 7: Run to verify failure**

Run: `uv run pytest tests/unit/test_rules_registry.py -v`
Expected: FAIL — `ModuleNotFoundError: einvoice_core.rules_registry`

- [ ] **Step 8: Implement `src/einvoice_core/rules_registry.py`**

```python
from dataclasses import dataclass
from pathlib import Path

import yaml

RULES_DIR = Path(__file__).resolve().parents[2] / "rules"


@dataclass(frozen=True)
class ScenarioResources:
    xsd: Path
    en16931: Path
    xrechnung: Path


def load_manifest(rules_dir: Path = RULES_DIR) -> dict[str, ScenarioResources]:
    raw = yaml.safe_load((rules_dir / "manifest.yaml").read_text())
    return {
        name: ScenarioResources(
            xsd=rules_dir / entry["xsd"],
            en16931=rules_dir / entry["en16931"],
            xrechnung=rules_dir / entry["xrechnung"],
        )
        for name, entry in raw.items()
    }
```

- [ ] **Step 9: Run to verify pass**

Run: `uv run pytest tests/unit/test_rules_registry.py -v`
Expected: 3 PASS. If a path assertion fails, fix `manifest.yaml` (wrong discovered path), not the test.

- [ ] **Step 10: Commit**

```bash
git add -A
git commit -m "feat: vendor KoSIT XRechnung 3.0.2 artefacts, manifest, official test corpus"
```

---

### Task 3: Core models + hardened XML parsing

**Files:**
- Create: `src/einvoice_core/models.py`, `src/einvoice_core/xmlparse.py`
- Test: `tests/unit/test_models.py`, `tests/unit/test_xmlparse.py`

**Interfaces:**
- Consumes: nothing.
- Produces (exact, used by every later task):
  - `models.Severity` (StrEnum: `FATAL="fatal"`, `WARNING="warning"`)
  - `models.Verdict` (StrEnum: `VALID="valid"`, `INVALID="invalid"`, `UNSUPPORTED_PROFILE="unsupported_profile"`, `ERROR="error"`)
  - `models.Syntax` (StrEnum: `UBL_INVOICE="ubl-invoice"`, `UBL_CREDIT_NOTE="ubl-creditnote"`, `CII="cii"`) — values match manifest keys
  - `models.Explanation(title: str, detail: str, fix: str)` frozen dataclass
  - `models.Finding(rule_id: str, severity: Severity, message: str, location: str | None = None, line: int | None = None, explanation: Explanation | None = None)` frozen dataclass
  - `models.InvoiceMeta(source_format: str, syntax: Syntax | None = None, customization_id: str | None = None, zugferd_profile: str | None = None, xrechnung: bool = False)` frozen dataclass
  - `models.ValidationResult(verdict: Verdict, meta: InvoiceMeta, findings: tuple[Finding, ...] = ())` frozen dataclass with properties `fatal_count: int`, `warning_count: int`
  - `xmlparse.XMLParseError(message, line: int | None, column: int | None)` exception
  - `xmlparse.safe_parse(data: bytes) -> lxml.etree._Element` — raises `XMLParseError` on malformed XML **and** on any input containing a DTD/DOCTYPE

- [ ] **Step 1: Write failing tests `tests/unit/test_models.py`**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/einvoice_core/models.py`**

```python
from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    FATAL = "fatal"
    WARNING = "warning"


class Verdict(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    UNSUPPORTED_PROFILE = "unsupported_profile"
    ERROR = "error"


class Syntax(StrEnum):
    UBL_INVOICE = "ubl-invoice"
    UBL_CREDIT_NOTE = "ubl-creditnote"
    CII = "cii"


@dataclass(frozen=True)
class Explanation:
    title: str
    detail: str
    fix: str


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    message: str
    location: str | None = None
    line: int | None = None
    explanation: Explanation | None = None


@dataclass(frozen=True)
class InvoiceMeta:
    source_format: str
    syntax: Syntax | None = None
    customization_id: str | None = None
    zugferd_profile: str | None = None
    xrechnung: bool = False


@dataclass(frozen=True)
class ValidationResult:
    verdict: Verdict
    meta: InvoiceMeta
    findings: tuple[Finding, ...] = ()

    @property
    def fatal_count(self) -> int:
        return sum(1 for f in self.findings if f.severity is Severity.FATAL)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity is Severity.WARNING)
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_models.py -v` — Expected: 3 PASS

- [ ] **Step 5: Write failing tests `tests/unit/test_xmlparse.py`**

```python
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
```

- [ ] **Step 6: Run to verify failure**

Run: `uv run pytest tests/unit/test_xmlparse.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 7: Implement `src/einvoice_core/xmlparse.py`**

```python
from lxml import etree


class XMLParseError(Exception):
    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        super().__init__(message)
        self.line = line
        self.column = column


# Reject DTDs before parsing: the validator processes untrusted uploads, and
# rejecting <!DOCTYPE outright closes XXE and entity-expansion attacks. Real
# e-invoices never carry a DTD.
_DOCTYPE_MARKER = b"<!DOCTYPE"

_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    dtd_validation=False,
    huge_tree=False,
)


def safe_parse(data: bytes) -> etree._Element:
    if _DOCTYPE_MARKER in data[:4096] or _DOCTYPE_MARKER in data:
        raise XMLParseError("Input contains a DTD (DOCTYPE), which is not allowed.")
    try:
        return etree.fromstring(data, parser=_PARSER)
    except etree.XMLSyntaxError as e:
        line, column = (e.position or (None, None))
        raise XMLParseError(str(e), line=line, column=column) from e
```

- [ ] **Step 8: Run to verify pass**

Run: `uv run pytest tests/unit/test_xmlparse.py tests/unit/test_models.py -v` — Expected: all PASS

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "feat: core models + DTD-rejecting hardened XML parsing"
```

---

### Task 4: Input detection

**Files:**
- Create: `src/einvoice_core/detect.py`
- Test: `tests/unit/test_detect.py`

**Interfaces:**
- Consumes: `models.Syntax`; `xmlparse.safe_parse` (in tests).
- Produces (exact):
  - `detect.InputKind` (StrEnum: `PDF="pdf"`, `XML="xml"`, `UNKNOWN="unknown"`)
  - `detect.detect_kind(data: bytes) -> InputKind` — magic-byte/lead-character sniff, no parsing
  - `detect.detect_syntax(root: lxml.etree._Element) -> Syntax | None` — namespace-based, `None` if not an e-invoice root
  - `detect.get_customization_id(root: etree._Element, syntax: Syntax) -> str | None` — BT-24 specification identifier
  - `detect.is_xrechnung(customization_id: str | None) -> bool` — case-insensitive substring `"xrechnung"`

Namespace facts (correct, use verbatim):
- UBL Invoice root ns: `urn:oasis:names:specification:ubl:schema:xsd:Invoice-2`, local name `Invoice`
- UBL CreditNote root ns: `urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2`, local name `CreditNote`
- UBL CustomizationID: child `CustomizationID` in ns `urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2`
- CII root ns: `urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100`, local name `CrossIndustryInvoice`
- CII specification identifier path: `ExchangedDocumentContext/GuidelineSpecifiedDocumentContextParameter/ID` where `ExchangedDocumentContext` is in the root (`rsm`) ns and the two inner elements are in ns `urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100` (`ram`)

- [ ] **Step 1: Write failing tests `tests/unit/test_detect.py`**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_detect.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/einvoice_core/detect.py`**

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_detect.py -v` — Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat: input kind + syntax detection, CustomizationID extraction"
```

---

### Task 5: XSD validation

**Files:**
- Create: `src/einvoice_core/xsd.py`, `tests/conftest.py`
- Test: `tests/unit/test_xsd.py`

**Interfaces:**
- Consumes: `models.Finding`, `models.Severity`; `rules_registry.load_manifest`; corpus files in `tests/corpus/instances/`.
- Produces (exact): `xsd.validate_xsd(root: etree._Element, xsd_path: Path) -> list[Finding]` — empty list = schema-valid; findings have `rule_id="XSD"`, `severity=Severity.FATAL`, `message` = lxml error text, `line` = error line. Schemas are cached per path (parse once per process).
- Also produces shared test fixtures in `tests/conftest.py`: `corpus_ubl_invoice_path` (first corpus file whose root is a UBL Invoice), `corpus_cii_path` (first CII corpus file) — used by Tasks 6, 9, 10.

- [ ] **Step 1: Write `tests/conftest.py`**

Corpus file names vary between test-suite releases, so fixtures select by *root element*, not filename.

```python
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
```

- [ ] **Step 2: Write failing tests `tests/unit/test_xsd.py`**

```python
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
    findings = validate_xsd(root, load_manifest()["ubl-invoice"].xsd)
    assert findings, "expected schema errors"
    f = findings[0]
    assert f.rule_id == "XSD"
    assert f.severity is Severity.FATAL
    assert f.line is not None
```

- [ ] **Step 3: Run to verify failure**

Run: `uv run pytest tests/unit/test_xsd.py -v` — Expected: FAIL, `ModuleNotFoundError: einvoice_core.xsd`

- [ ] **Step 4: Implement `src/einvoice_core/xsd.py`**

```python
from functools import lru_cache
from pathlib import Path

from lxml import etree

from einvoice_core.models import Finding, Severity


@lru_cache(maxsize=8)
def _schema(xsd_path: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(xsd_path))


def validate_xsd(root: etree._Element, xsd_path: Path) -> list[Finding]:
    schema = _schema(str(xsd_path))
    if schema.validate(root):
        return []
    return [
        Finding(
            rule_id="XSD",
            severity=Severity.FATAL,
            message=err.message,
            line=err.line if err.line and err.line > 0 else None,
        )
        for err in schema.error_log
    ]
```

- [ ] **Step 5: Run to verify pass**

Run: `uv run pytest tests/unit/test_xsd.py -v` — Expected: 3 PASS (first run is slower: UBL schema parse is heavy; cache makes the rest fast)

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat: XSD validation with cached schemas + corpus fixtures"
```

---

### Task 6: Schematron runner + SVRL parsing

The heart of the engine: run the official compiled XSLTs via Saxon, parse the SVRL report into Findings.

**Files:**
- Create: `src/einvoice_core/schematron.py`, `src/einvoice_core/svrl.py`
- Test: `tests/unit/test_schematron.py`, `tests/unit/test_svrl.py`

**Interfaces:**
- Consumes: `rules_registry.load_manifest`; `models.Finding/Severity`; saxonche invocation pattern proven in Task 1; corpus fixtures from Task 5.
- Produces (exact):
  - `schematron.SchematronRunner` with method `run(self, xml: bytes, xslt_path: Path) -> str` (returns SVRL XML string); compiled stylesheets cached per path on the instance
  - `schematron.get_runner() -> SchematronRunner` — process-wide singleton (Saxon processor creation is expensive; one per process)
  - `svrl.parse_svrl(svrl_xml: str, source_root: etree._Element | None = None) -> list[Finding]` — one Finding per `svrl:failed-assert` / `svrl:successful-report`; `rule_id` from `@id`, severity from `@flag` (`"warning"` → WARNING, anything else → FATAL), message from child `svrl:text`, `location` from `@location` verbatim, `line` resolved against `source_root` when possible else `None`

SVRL facts: namespace `http://purl.oclc.org/dsdl/svrl`; report root `schematron-output`; failures are `failed-assert` elements (and `successful-report` for report-type rules) with attributes `id`, `flag`, `location`, child element `text`. Location strings from the official XSLTs use Clark-ish steps like `/Q{urn:...}Invoice[1]/Q{urn:...}ID[1]` (Saxon) — the line resolver handles that form and returns `None` for anything else.

- [ ] **Step 1: Write failing tests `tests/unit/test_svrl.py`** (pure parsing, no Saxon — fast)

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_svrl.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/einvoice_core/svrl.py`**

```python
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
        severity = Severity.WARNING if el.get("flag") == "warning" else Severity.FATAL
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
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_svrl.py -v` — Expected: 3 PASS

- [ ] **Step 5: Write failing tests `tests/unit/test_schematron.py`** (real Saxon + real official rules + real corpus)

```python
from copy import deepcopy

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
```

- [ ] **Step 6: Run to verify failure**

Run: `uv run pytest tests/unit/test_schematron.py -v` — Expected: FAIL, `ModuleNotFoundError: einvoice_core.schematron`

- [ ] **Step 7: Implement `src/einvoice_core/schematron.py`**

```python
import threading
from pathlib import Path

from saxonche import PySaxonProcessor


class SchematronRunner:
    """Runs official compiled Schematron-XSLTs. One Saxon processor per
    process; compiled stylesheets cached per path. Saxon usage is serialized
    with a lock — SaxonC-HE contexts are not guaranteed thread-safe."""

    def __init__(self) -> None:
        self._proc = PySaxonProcessor(license=False)
        self._xslt = self._proc.new_xslt30_processor()
        self._compiled: dict[str, object] = {}
        self._lock = threading.Lock()

    def run(self, xml: bytes, xslt_path: Path) -> str:
        key = str(xslt_path)
        with self._lock:
            if key not in self._compiled:
                self._compiled[key] = self._xslt.compile_stylesheet(stylesheet_file=key)
            node = self._proc.parse_xml(xml_text=xml.decode("utf-8"))
            result = self._compiled[key].transform_to_string(xdm_node=node)
        if result is None:
            raise RuntimeError(f"Saxon transform produced no output for {xslt_path.name}")
        return result


_runner: SchematronRunner | None = None
_runner_lock = threading.Lock()


def get_runner() -> SchematronRunner:
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = SchematronRunner()
        return _runner
```

Note: if `transform_to_string(xdm_node=...)` raises with the installed saxonche 13.0.0 API, use the invocation pattern recorded in Task 1's smoke test — they must match.

- [ ] **Step 8: Run to verify pass**

Run: `uv run pytest tests/unit/test_schematron.py -v`
Expected: 4 PASS. First run compiles the official XSLTs (they're large — allow ~10–30 s). If `test_removing_buyer_reference_triggers_br_de_15` fails because the chosen corpus instance lacks `BuyerReference`, pick a corpus instance that has one (adjust the conftest fixture to prefer files containing `<cbc:BuyerReference`) — do not weaken the assertion.

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "feat: Saxon schematron runner + SVRL parser with line resolution"
```

---

### Task 7: Explanation layer + seed content

**Files:**
- Create: `src/einvoice_core/explain.py`, `rules/explanations/core.yaml`, `rules/explanations/errors.yaml`
- Test: `tests/unit/test_explain.py`

**Interfaces:**
- Consumes: `models.Finding/Explanation`; `rules_registry.RULES_DIR`.
- Produces (exact):
  - `explain.load_explanations(directory: Path = RULES_DIR / "explanations") -> dict[str, dict]` — merges all `*.yaml` in the dir; cached with `lru_cache`
  - `explain.attach_explanations(findings: list[Finding], lang: str) -> list[Finding]` — returns new Findings with `explanation` set when the rule is curated (fallback chain: requested lang → `en` → none); non-curated findings pass through unchanged
- YAML entry format (exact — Tasks 9, 11, 14 rely on it):

```yaml
RULE-ID:
  en: {title: "...", detail: "...", fix: "..."}
  de: {title: "...", detail: "...", fix: "..."}
```

- [ ] **Step 1: Verify official rule texts before writing content**

For every Schematron rule ID you are about to explain, read its official assertion text from the vendored XSLTs first:

```bash
for id in BR-02 BR-16 BR-CO-10 BR-CO-13 BR-CO-14 BR-CO-15 BR-CO-25 BR-S-08 BR-DE-1 BR-DE-5 BR-DE-6 BR-DE-15 BR-DE-23; do
  echo "== $id =="; grep -rho "id=\"$id\"[^>]*" rules/vendor/kosit-config --include="*.xsl" | head -2
  grep -rh -A2 "id=\"$id\"" rules/vendor/kosit-config --include="*.xsl" | grep -o ">[^<]\{20,\}<" | head -2
done
```

If any seed rule ID below doesn't exist in the vendored XSLTs (rule sets evolve), drop it and note the substitution in the commit message. **Never ship an explanation whose claim you haven't checked against the official rule text.**

- [ ] **Step 2: Write `rules/explanations/errors.yaml`** (pseudo rules — processing failures; complete content, adjust tone only)

```yaml
XSD:
  en:
    title: "The XML structure is invalid"
    detail: "Before any business rules run, the file must match the official XML schema (XSD). This error means an element is missing, misplaced, or unknown — the message shows the schema's exact complaint and line number."
    fix: "Fix the element named in the message. Compare your XML against a known-good example. Structural errors must be fixed first: business-rule results are meaningless until the schema passes."
  de:
    title: "Die XML-Struktur ist ungültig"
    detail: "Bevor Geschäftsregeln geprüft werden, muss die Datei dem offiziellen XML-Schema (XSD) entsprechen. Dieser Fehler bedeutet: ein Element fehlt, steht an der falschen Stelle oder ist unbekannt — die Meldung nennt die genaue Schema-Beanstandung und Zeilennummer."
    fix: "Korrigieren Sie das in der Meldung genannte Element. Vergleichen Sie Ihr XML mit einem gültigen Beispiel. Strukturfehler müssen zuerst behoben werden — Geschäftsregel-Ergebnisse sind erst nach bestandener Schemaprüfung aussagekräftig."
PARSE:
  en:
    title: "The file is not well-formed XML"
    detail: "The file could not be read as XML at all — for example an unclosed tag, invalid characters, or a truncated file."
    fix: "Open the file in an XML-aware editor and fix the syntax error at the reported line/column. If the file was exported by software, the export itself is likely broken."
  de:
    title: "Die Datei ist kein wohlgeformtes XML"
    detail: "Die Datei konnte gar nicht als XML gelesen werden — z. B. wegen eines nicht geschlossenen Tags, ungültiger Zeichen oder einer abgeschnittenen Datei."
    fix: "Öffnen Sie die Datei in einem XML-Editor und beheben Sie den Syntaxfehler an der angegebenen Zeile/Spalte. Wurde die Datei von einer Software exportiert, ist vermutlich der Export selbst fehlerhaft."
PDF-NO-XML:
  en:
    title: "This PDF contains no embedded e-invoice XML"
    detail: "A ZUGFeRD/Factur-X invoice is a PDF with a machine-readable XML file embedded inside. This PDF has no such attachment — it is a plain PDF, which does not satisfy the German B2B e-invoicing mandate."
    fix: "Generate the invoice with software that produces real ZUGFeRD/Factur-X (PDF/A-3 with embedded XML), or send an XRechnung XML file instead. Simply printing or scanning to PDF is not enough."
  de:
    title: "Dieses PDF enthält kein eingebettetes E-Rechnungs-XML"
    detail: "Eine ZUGFeRD-/Factur-X-Rechnung ist ein PDF mit einer eingebetteten, maschinenlesbaren XML-Datei. Dieses PDF enthält keinen solchen Anhang — es ist ein einfaches PDF und erfüllt die deutsche B2B-E-Rechnungspflicht nicht."
    fix: "Erzeugen Sie die Rechnung mit Software, die echtes ZUGFeRD/Factur-X erzeugt (PDF/A-3 mit eingebettetem XML), oder versenden Sie stattdessen eine XRechnung-XML-Datei. Ein einfacher PDF-Ausdruck oder Scan genügt nicht."
PDF-ENCRYPTED:
  en:
    title: "The PDF is password-protected"
    detail: "Encrypted PDFs cannot be read, so the embedded invoice XML (if any) cannot be checked."
    fix: "Remove the password protection and upload the file again."
  de:
    title: "Das PDF ist passwortgeschützt"
    detail: "Verschlüsselte PDFs können nicht gelesen werden, daher kann das eingebettete Rechnungs-XML (falls vorhanden) nicht geprüft werden."
    fix: "Entfernen Sie den Passwortschutz und laden Sie die Datei erneut hoch."
PDF-CORRUPT:
  en:
    title: "The PDF file is damaged"
    detail: "The file identifies itself as a PDF but could not be opened — it is corrupted or incomplete."
    fix: "Re-export or re-download the file and try again."
  de:
    title: "Die PDF-Datei ist beschädigt"
    detail: "Die Datei gibt sich als PDF aus, konnte aber nicht geöffnet werden — sie ist beschädigt oder unvollständig."
    fix: "Exportieren oder laden Sie die Datei erneut und versuchen Sie es noch einmal."
SIZE-LIMIT:
  en:
    title: "The file is too large"
    detail: "Uploads are limited to 10 MB. Legitimate e-invoices are far smaller; this limit protects the free service."
    fix: "Check you uploaded the right file. If your invoice PDF exceeds 10 MB due to scans/attachments, validate the extracted XML directly."
  de:
    title: "Die Datei ist zu groß"
    detail: "Uploads sind auf 10 MB begrenzt. Echte E-Rechnungen sind deutlich kleiner; das Limit schützt den kostenlosen Dienst."
    fix: "Prüfen Sie, ob Sie die richtige Datei hochgeladen haben. Falls Ihr Rechnungs-PDF wegen Scans/Anlagen über 10 MB liegt, validieren Sie direkt das extrahierte XML."
UNKNOWN-FORMAT:
  en:
    title: "This doesn't look like an e-invoice"
    detail: "The input is neither XML nor PDF, or the XML root element is not an EN 16931 invoice type (UBL Invoice, UBL CreditNote, or UN/CEFACT CrossIndustryInvoice)."
    fix: "Upload the invoice XML itself (XRechnung) or the ZUGFeRD/Factur-X PDF. Word documents, images, and plain-text files cannot be validated."
  de:
    title: "Das sieht nicht nach einer E-Rechnung aus"
    detail: "Die Eingabe ist weder XML noch PDF, oder das XML-Wurzelelement ist kein EN-16931-Rechnungstyp (UBL Invoice, UBL CreditNote oder UN/CEFACT CrossIndustryInvoice)."
    fix: "Laden Sie die Rechnungs-XML selbst (XRechnung) oder das ZUGFeRD-/Factur-X-PDF hoch. Word-Dokumente, Bilder und Textdateien können nicht validiert werden."
PROFILE-NOT-EN16931:
  en:
    title: "This ZUGFeRD profile is not a full e-invoice"
    detail: "The embedded XML declares the MINIMUM or BASIC WL profile. These carry only summary data, are not EN 16931-compliant, and will not count as valid e-invoices under the German B2B mandate (from 2027/2028)."
    fix: "Configure your invoicing software to emit at least the EN 16931 (COMFORT) profile — or BASIC if line items suffice. MINIMUM/BASIC WL are transitional formats only."
  de:
    title: "Dieses ZUGFeRD-Profil ist keine vollwertige E-Rechnung"
    detail: "Das eingebettete XML deklariert das Profil MINIMUM oder BASIC WL. Diese enthalten nur Summendaten, sind nicht EN-16931-konform und gelten unter der deutschen B2B-Pflicht (ab 2027/2028) nicht als gültige E-Rechnung."
    fix: "Stellen Sie Ihre Rechnungssoftware auf mindestens das Profil EN 16931 (COMFORT) um — oder BASIC, falls Positionsdaten genügen. MINIMUM/BASIC WL sind reine Übergangsformate."
TIMEOUT:
  en:
    title: "Validation took too long"
    detail: "Rule checking exceeded the time limit. This usually means an unusually huge or pathological file."
    fix: "Try again with the actual invoice file. If a legitimate invoice consistently times out, contact us."
  de:
    title: "Die Prüfung hat zu lange gedauert"
    detail: "Die Regelprüfung hat das Zeitlimit überschritten. Ursache ist meist eine ungewöhnlich große oder fehlerhafte Datei."
    fix: "Versuchen Sie es mit der eigentlichen Rechnungsdatei erneut. Falls eine echte Rechnung wiederholt scheitert, kontaktieren Sie uns."
```

- [ ] **Step 3: Write `rules/explanations/core.yaml`** (Schematron rules; 13 seed entries — same YAML shape. Full EN+DE content required for each; the entries below are complete for the four hardest, write the remaining nine in the same voice after verifying official texts in Step 1: BR-16, BR-CO-13, BR-CO-14, BR-CO-15, BR-CO-25, BR-S-08, BR-DE-1, BR-DE-5, BR-DE-6.)

```yaml
BR-02:
  en:
    title: "Invoice number is missing"
    detail: "Every invoice must carry an invoice number (field BT-1). It identifies the invoice uniquely in your sequence and is legally required."
    fix: "UBL: add <cbc:ID>2026-0042</cbc:ID> directly under the root element. CII: add ram:ID under rsm:ExchangedDocument."
  de:
    title: "Die Rechnungsnummer fehlt"
    detail: "Jede Rechnung muss eine Rechnungsnummer tragen (Feld BT-1). Sie identifiziert die Rechnung eindeutig in Ihrem Nummernkreis und ist gesetzlich vorgeschrieben."
    fix: "UBL: <cbc:ID>2026-0042</cbc:ID> direkt unter dem Wurzelelement ergänzen. CII: ram:ID unter rsm:ExchangedDocument ergänzen."
BR-CO-10:
  en:
    title: "Line totals don't add up"
    detail: "The 'sum of invoice line net amounts' (BT-106) must exactly equal the sum of every line's net amount (BT-131). Even a 1-cent rounding difference fails this rule."
    fix: "Recompute BT-106 as the exact sum of all line net amounts. Round each line first, then sum — do not sum unrounded values and round the total."
  de:
    title: "Die Positionssummen stimmen nicht"
    detail: "Die 'Summe der Nettobeträge aller Positionen' (BT-106) muss exakt der Summe der Nettobeträge jeder Position (BT-131) entsprechen. Schon 1 Cent Rundungsdifferenz verletzt die Regel."
    fix: "BT-106 als exakte Summe aller Positions-Nettobeträge neu berechnen. Erst jede Position runden, dann summieren — nicht ungerundete Werte summieren und das Ergebnis runden."
BR-DE-15:
  en:
    title: "Buyer reference (Leitweg-ID) is missing"
    detail: "XRechnung requires the Buyer reference field (BT-10). For invoices to German public-sector buyers this carries the Leitweg-ID that routes your invoice to the right authority; B2B buyers may require their own reference here."
    fix: "UBL: add <cbc:BuyerReference>991-33333TEST-33</cbc:BuyerReference>. CII: add ram:BuyerReference under the ApplicableHeaderTradeAgreement. Ask your buyer for the correct value."
  de:
    title: "Die Käuferreferenz (Leitweg-ID) fehlt"
    detail: "XRechnung verlangt das Feld Käuferreferenz (BT-10). Bei Rechnungen an öffentliche Auftraggeber enthält es die Leitweg-ID, die Ihre Rechnung zur richtigen Stelle leitet; B2B-Käufer können hier eine eigene Referenz verlangen."
    fix: "UBL: <cbc:BuyerReference>991-33333TEST-33</cbc:BuyerReference> ergänzen. CII: ram:BuyerReference im ApplicableHeaderTradeAgreement ergänzen. Fragen Sie Ihren Käufer nach dem korrekten Wert."
BR-DE-23:
  en:
    title: "Credit-transfer payment needs an IBAN"
    detail: "When the payment means is SEPA credit transfer, XRechnung requires the payment account information (IBAN) so the buyer can actually pay."
    fix: "Add the payee account: UBL cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID with the IBAN. Check the payment means code matches how you expect to be paid."
  de:
    title: "Bei Überweisung muss eine IBAN angegeben sein"
    detail: "Ist als Zahlungsart Überweisung (SEPA) angegeben, verlangt XRechnung die Kontoverbindung (IBAN), damit der Käufer tatsächlich zahlen kann."
    fix: "Empfängerkonto ergänzen: UBL cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID mit der IBAN. Prüfen Sie, ob der Zahlungsart-Code zur gewünschten Zahlweise passt."
# ... BR-16, BR-CO-13, BR-CO-14, BR-CO-15, BR-CO-25, BR-S-08, BR-DE-1, BR-DE-5, BR-DE-6
# (write during this task, same structure, verified against official texts)
```

- [ ] **Step 4: Write failing tests `tests/unit/test_explain.py`**

```python
from einvoice_core.explain import attach_explanations, load_explanations
from einvoice_core.models import Finding, Severity


def _f(rule_id: str) -> Finding:
    return Finding(rule_id=rule_id, severity=Severity.FATAL, message="raw text")


def test_loads_and_merges_yaml_files():
    ex = load_explanations()
    assert "BR-02" in ex          # from core.yaml
    assert "PDF-NO-XML" in ex     # from errors.yaml


def test_seed_rules_have_full_bilingual_content():
    ex = load_explanations()
    seeds = ["BR-02", "BR-16", "BR-CO-10", "BR-CO-13", "BR-CO-14", "BR-CO-15",
             "BR-CO-25", "BR-S-08", "BR-DE-1", "BR-DE-5", "BR-DE-6", "BR-DE-15",
             "BR-DE-23", "XSD", "PARSE", "PDF-NO-XML", "PDF-ENCRYPTED",
             "PDF-CORRUPT", "SIZE-LIMIT", "UNKNOWN-FORMAT",
             "PROFILE-NOT-EN16931", "TIMEOUT"]
    for rule in seeds:
        for lang in ("en", "de"):
            entry = ex[rule][lang]
            assert entry["title"] and entry["detail"] and entry["fix"], f"{rule}/{lang}"


def test_attach_known_rule_de():
    out = attach_explanations([_f("BR-02")], lang="de")
    assert out[0].explanation is not None
    assert "Rechnungsnummer" in out[0].explanation.title


def test_attach_unknown_rule_passthrough():
    out = attach_explanations([_f("BR-ZZ-99")], lang="en")
    assert out[0].explanation is None
    assert out[0].message == "raw text"


def test_unknown_lang_falls_back_to_en():
    out = attach_explanations([_f("BR-02")], lang="fr")
    assert out[0].explanation is not None
    assert "Invoice number" in out[0].explanation.title
```

- [ ] **Step 5: Run to verify failure**

Run: `uv run pytest tests/unit/test_explain.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 6: Implement `src/einvoice_core/explain.py`**

```python
from functools import lru_cache
from pathlib import Path

import yaml

from einvoice_core.models import Explanation, Finding
from einvoice_core.rules_registry import RULES_DIR

EXPLANATIONS_DIR = RULES_DIR / "explanations"


@lru_cache(maxsize=1)
def _load(directory: str) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for path in sorted(Path(directory).glob("*.yaml")):
        merged.update(yaml.safe_load(path.read_text()) or {})
    return merged


def load_explanations(directory: Path = EXPLANATIONS_DIR) -> dict[str, dict]:
    return _load(str(directory))


def attach_explanations(findings: list[Finding], lang: str) -> list[Finding]:
    table = load_explanations()
    out: list[Finding] = []
    for f in findings:
        entry = table.get(f.rule_id)
        localized = entry.get(lang) or entry.get("en") if entry else None
        if localized:
            explanation = Explanation(
                title=localized["title"], detail=localized["detail"], fix=localized["fix"]
            )
            out.append(Finding(
                rule_id=f.rule_id, severity=f.severity, message=f.message,
                location=f.location, line=f.line, explanation=explanation,
            ))
        else:
            out.append(f)
    return out
```

- [ ] **Step 7: Run to verify pass**

Run: `uv run pytest tests/unit/test_explain.py -v` — Expected: 5 PASS (requires the nine remaining core.yaml entries from Step 3 to be written)

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "feat: explanation layer + 22 seed EN/DE explanations"
```

---

### Task 8: ZUGFeRD/Factur-X PDF extraction

**Files:**
- Create: `src/einvoice_core/extract.py`
- Test: `tests/unit/test_extract.py`

**Interfaces:**
- Consumes: `xmlparse.safe_parse` (tests); corpus CII fixture from Task 5.
- Produces (exact):
  - `extract.PdfExtractionError(reason: str)` — exception; `reason` is one of the pseudo rule IDs `"PDF-NO-XML"`, `"PDF-ENCRYPTED"`, `"PDF-CORRUPT"` (pipeline maps it straight to a Finding)
  - `extract.extract_xml(pdf: bytes) -> tuple[bytes, str]` — (embedded XML bytes, attachment filename)
  - `extract.detect_zugferd_profile(guideline_id: str | None) -> str` — one of `"MINIMUM"`, `"BASIC-WL"`, `"BASIC"`, `"EN16931"`, `"EXTENDED"`, `"XRECHNUNG"`, `"UNKNOWN"`
  - `extract.KNOWN_ATTACHMENT_NAMES: tuple[str, ...]` = `("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml")` (matched case-insensitively)

Guideline URN facts (substring checks, order matters): `minimum` → MINIMUM; `basicwl` → BASIC-WL (check before `basic`); `xrechnung` → XRECHNUNG; `extended` → EXTENDED; contains `basic` → BASIC; starts with `urn:cen.eu:en16931:2017` (no qualifier matched above) → EN16931; anything else/None → UNKNOWN.

Test fixtures are built programmatically with pikepdf (no licensing questions, fully hermetic): a helper creates a minimal one-page PDF and attaches arbitrary bytes under a given name.

- [ ] **Step 1: Write failing tests `tests/unit/test_extract.py`**

```python
import io

import pikepdf
import pytest

from einvoice_core.extract import (
    KNOWN_ATTACHMENT_NAMES, PdfExtractionError, detect_zugferd_profile, extract_xml,
)


def _pdf_with_attachment(name: str | None, content: bytes = b"<x/>") -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if name is not None:
        pdf.attachments[name] = pikepdf.AttachedFileSpec(pdf, content, filename=name)
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def test_extracts_facturx_attachment(corpus_cii_path):
    xml = corpus_cii_path.read_bytes()
    data, name = extract_xml(_pdf_with_attachment("factur-x.xml", xml))
    assert name == "factur-x.xml"
    assert data == xml


def test_attachment_name_is_case_insensitive():
    _, name = extract_xml(_pdf_with_attachment("Factur-X.xml"))
    assert name == "Factur-X.xml"


def test_plain_pdf_raises_no_xml():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(_pdf_with_attachment(None))
    assert exc.value.reason == "PDF-NO-XML"


def test_unrelated_attachment_raises_no_xml():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(_pdf_with_attachment("notes.txt"))
    assert exc.value.reason == "PDF-NO-XML"


def test_garbage_bytes_raise_corrupt():
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(b"%PDF-1.7 then garbage")
    assert exc.value.reason == "PDF-CORRUPT"


def test_encrypted_pdf_raises_encrypted():
    pdf = pikepdf.new()
    pdf.add_blank_page()
    buf = io.BytesIO()
    pdf.save(buf, encryption=pikepdf.Encryption(owner="o", user="u"))
    with pytest.raises(PdfExtractionError) as exc:
        extract_xml(buf.getvalue())
    assert exc.value.reason == "PDF-ENCRYPTED"


@pytest.mark.parametrize("urn,profile", [
    ("urn:factur-x.eu:1p0:minimum", "MINIMUM"),
    ("urn:factur-x.eu:1p0:basicwl", "BASIC-WL"),
    ("urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic", "BASIC"),
    ("urn:cen.eu:en16931:2017", "EN16931"),
    ("urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended", "EXTENDED"),
    ("urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0", "XRECHNUNG"),
    (None, "UNKNOWN"),
    ("urn:something:else", "UNKNOWN"),
])
def test_profile_detection(urn, profile):
    assert detect_zugferd_profile(urn) == profile
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_extract.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/einvoice_core/extract.py`**

```python
import io

import pikepdf

KNOWN_ATTACHMENT_NAMES: tuple[str, ...] = (
    "factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml",
)


class PdfExtractionError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def extract_xml(pdf: bytes) -> tuple[bytes, str]:
    try:
        doc = pikepdf.open(io.BytesIO(pdf))
    except pikepdf.PasswordError as e:
        raise PdfExtractionError("PDF-ENCRYPTED") from e
    except pikepdf.PdfError as e:
        raise PdfExtractionError("PDF-CORRUPT") from e
    with doc:
        for name, spec in doc.attachments.items():
            if name.lower() in KNOWN_ATTACHMENT_NAMES:
                return spec.get_file().read_bytes(), name
    raise PdfExtractionError("PDF-NO-XML")


def detect_zugferd_profile(guideline_id: str | None) -> str:
    if not guideline_id:
        return "UNKNOWN"
    g = guideline_id.lower()
    if "minimum" in g:
        return "MINIMUM"
    if "basicwl" in g:
        return "BASIC-WL"
    if "xrechnung" in g:
        return "XRECHNUNG"
    if "extended" in g:
        return "EXTENDED"
    if "basic" in g:
        return "BASIC"
    if g.startswith("urn:cen.eu:en16931:2017"):
        return "EN16931"
    return "UNKNOWN"
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_extract.py -v`
Expected: all PASS. If `pikepdf.AttachedFileSpec(pdf, content, filename=name)` doesn't match the installed pikepdf API, check `python -c "import pikepdf; help(pikepdf.AttachedFileSpec)"` and adjust the *test helper* — the production code path (`doc.attachments` mapping + `get_file().read_bytes()`) is the stable public API.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat: ZUGFeRD/Factur-X PDF extraction + profile detection"
```

---

### Task 9: Pipeline orchestration

Everything before this validates one stage; this task wires bytes → `ValidationResult`.

**Files:**
- Create: `src/einvoice_core/pipeline.py`
- Test: `tests/unit/test_pipeline.py`

**Interfaces:**
- Consumes: every core module built so far (exact names in their task Interfaces blocks).
- Produces (exact — the web layer and conformance harness call only this):
  - `pipeline.validate(data: bytes, *, lang: str = "en", xrechnung: bool | None = None, max_bytes: int = DEFAULT_MAX_BYTES) -> ValidationResult`
    - `xrechnung=None` → auto-detect via `is_xrechnung(customization_id)`; `True`/`False` force the KoSIT layer on/off
    - never raises for bad input — every failure becomes a `ValidationResult` with `verdict=ERROR` (or `UNSUPPORTED_PROFILE`) and one explained Finding
  - `pipeline.DEFAULT_MAX_BYTES = 10 * 1024 * 1024`
  - `pipeline.TRANSFORM_TIMEOUT_S = 20.0`

Flow (fail-fast): size cap → `detect_kind` → (PDF: `extract_xml`, parse, `detect_zugferd_profile`, gate MINIMUM/BASIC-WL) → `safe_parse` → `detect_syntax` → XSD (stop if fatal) → Schematron EN 16931 (+ XRechnung layer if applicable), time-boxed → SVRL parse with line resolution → `attach_explanations(findings, lang)` → verdict. Schematron runs execute in a 2-worker `ThreadPoolExecutor` with `future.result(timeout=TRANSFORM_TIMEOUT_S)`.

- [ ] **Step 1: Write failing tests `tests/unit/test_pipeline.py`**

```python
import io
from copy import deepcopy

import pikepdf
import pytest
from lxml import etree

from einvoice_core.models import Severity, Syntax, Verdict
from einvoice_core.pipeline import validate

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"


def _pdf_with(xml: bytes, name: str = "factur-x.xml") -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.attachments[name] = pikepdf.AttachedFileSpec(pdf, xml, filename=name)
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def _mutate_drop(path: str, ns: str, source: bytes) -> bytes:
    root = deepcopy(etree.fromstring(source))
    el = root.find(f"{{{ns}}}{path}")
    assert el is not None
    root.remove(el)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def test_valid_corpus_ubl_is_valid(corpus_ubl_invoice_path):
    result = validate(corpus_ubl_invoice_path.read_bytes())
    assert result.verdict is Verdict.VALID
    assert result.meta.syntax is Syntax.UBL_INVOICE
    assert result.meta.xrechnung is True          # corpus instances declare XRechnung
    assert result.fatal_count == 0


def test_broken_invoice_is_invalid_with_explained_br02(corpus_ubl_invoice_path):
    data = _mutate_drop("ID", _CBC, corpus_ubl_invoice_path.read_bytes())
    result = validate(data, lang="de")
    assert result.verdict is Verdict.INVALID
    br02 = [f for f in result.findings if f.rule_id == "BR-02"]
    assert br02 and br02[0].severity is Severity.FATAL
    assert br02[0].explanation is not None
    assert "Rechnungsnummer" in br02[0].explanation.title


def test_xrechnung_layer_can_be_disabled(corpus_ubl_invoice_path):
    data = _mutate_drop("BuyerReference", _CBC, corpus_ubl_invoice_path.read_bytes())
    with_layer = validate(data)                    # auto-detect -> XRechnung on
    without = validate(data, xrechnung=False)      # EN 16931 core only
    assert "BR-DE-15" in {f.rule_id for f in with_layer.findings}
    assert "BR-DE-15" not in {f.rule_id for f in without.findings}


def test_zugferd_pdf_roundtrip(corpus_cii_path):
    result = validate(_pdf_with(corpus_cii_path.read_bytes()))
    assert result.meta.source_format == "pdf"
    assert result.meta.syntax is Syntax.CII
    assert result.verdict in (Verdict.VALID, Verdict.INVALID)


def test_minimum_profile_pdf_is_unsupported():
    minimum_cii = b"""<rsm:CrossIndustryInvoice
      xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
      xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
      <rsm:ExchangedDocumentContext>
        <ram:GuidelineSpecifiedDocumentContextParameter>
          <ram:ID>urn:factur-x.eu:1p0:minimum</ram:ID>
        </ram:GuidelineSpecifiedDocumentContextParameter>
      </rsm:ExchangedDocumentContext>
    </rsm:CrossIndustryInvoice>"""
    result = validate(_pdf_with(minimum_cii))
    assert result.verdict is Verdict.UNSUPPORTED_PROFILE
    assert result.meta.zugferd_profile == "MINIMUM"
    assert result.findings[0].rule_id == "PROFILE-NOT-EN16931"
    assert result.findings[0].explanation is not None


def test_plain_pdf_is_error():
    pdf = pikepdf.new()
    pdf.add_blank_page()
    buf = io.BytesIO()
    pdf.save(buf)
    result = validate(buf.getvalue())
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "PDF-NO-XML"


def test_garbage_is_error():
    result = validate(b"not an invoice at all")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "UNKNOWN-FORMAT"


def test_oversize_is_error():
    result = validate(b"x" * 100, max_bytes=10)
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "SIZE-LIMIT"


def test_malformed_xml_is_error():
    result = validate(b"<Invoice><unclosed>")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "PARSE"


def test_non_invoice_xml_is_error():
    result = validate(b"<html><body>hi</body></html>")
    assert result.verdict is Verdict.ERROR
    assert result.findings[0].rule_id == "UNKNOWN-FORMAT"
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_pipeline.py -v` — Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/einvoice_core/pipeline.py`**

```python
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from pathlib import Path

from lxml import etree

from einvoice_core.detect import InputKind, detect_kind, detect_syntax, get_customization_id, is_xrechnung
from einvoice_core.explain import attach_explanations
from einvoice_core.extract import PdfExtractionError, detect_zugferd_profile, extract_xml
from einvoice_core.models import Finding, InvoiceMeta, Severity, ValidationResult, Verdict
from einvoice_core.rules_registry import load_manifest
from einvoice_core.schematron import get_runner
from einvoice_core.svrl import parse_svrl
from einvoice_core.xmlparse import XMLParseError, safe_parse
from einvoice_core.xsd import validate_xsd

DEFAULT_MAX_BYTES = 10 * 1024 * 1024
TRANSFORM_TIMEOUT_S = 20.0

_EXECUTOR = ThreadPoolExecutor(max_workers=2)

_UNSUPPORTED_PROFILES = ("MINIMUM", "BASIC-WL")


def _error(rule_id: str, message: str, lang: str, meta: InvoiceMeta,
           verdict: Verdict = Verdict.ERROR, line: int | None = None) -> ValidationResult:
    findings = attach_explanations(
        [Finding(rule_id=rule_id, severity=Severity.FATAL, message=message, line=line)], lang
    )
    return ValidationResult(verdict=verdict, meta=meta, findings=tuple(findings))


def _run_schematron(xml: bytes, xslt_path: Path) -> str:
    future = _EXECUTOR.submit(get_runner().run, xml, xslt_path)
    return future.result(timeout=TRANSFORM_TIMEOUT_S)


def validate(data: bytes, *, lang: str = "en", xrechnung: bool | None = None,
             max_bytes: int = DEFAULT_MAX_BYTES) -> ValidationResult:
    meta = InvoiceMeta(source_format="xml")
    if len(data) > max_bytes:
        return _error("SIZE-LIMIT", f"Input is {len(data)} bytes; limit is {max_bytes}.", lang, meta)

    kind = detect_kind(data)
    if kind is InputKind.UNKNOWN:
        return _error("UNKNOWN-FORMAT", "Input is neither XML nor PDF.", lang, meta)

    zugferd_profile: str | None = None
    if kind is InputKind.PDF:
        meta = InvoiceMeta(source_format="pdf")
        try:
            data, _name = extract_xml(data)
        except PdfExtractionError as e:
            return _error(e.reason, f"PDF extraction failed: {e.reason}", lang, meta)

    try:
        root = safe_parse(data)
    except XMLParseError as e:
        return _error("PARSE", str(e), lang, meta, line=e.line)

    syntax = detect_syntax(root)
    if syntax is None:
        return _error("UNKNOWN-FORMAT", f"Root element {root.tag!r} is not an EN 16931 invoice type.", lang, meta)

    customization_id = get_customization_id(root, syntax)
    if meta.source_format == "pdf":
        zugferd_profile = detect_zugferd_profile(customization_id)

    apply_xrechnung = is_xrechnung(customization_id) if xrechnung is None else xrechnung
    meta = InvoiceMeta(
        source_format=meta.source_format, syntax=syntax,
        customization_id=customization_id, zugferd_profile=zugferd_profile,
        xrechnung=apply_xrechnung,
    )

    if zugferd_profile in _UNSUPPORTED_PROFILES:
        return _error(
            "PROFILE-NOT-EN16931", f"ZUGFeRD profile {zugferd_profile} is not EN 16931-compliant.",
            lang, meta, verdict=Verdict.UNSUPPORTED_PROFILE,
        )

    resources = load_manifest()[syntax.value]

    findings = validate_xsd(root, resources.xsd)
    if findings:
        findings = attach_explanations(findings, lang)
        return ValidationResult(verdict=Verdict.INVALID, meta=meta, findings=tuple(findings))

    canonical = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    xslt_paths = [resources.en16931] + ([resources.xrechnung] if apply_xrechnung else [])
    all_findings: list[Finding] = []
    for xslt_path in xslt_paths:
        try:
            svrl = _run_schematron(canonical, xslt_path)
        except FuturesTimeout:
            return _error("TIMEOUT", f"Rule check exceeded {TRANSFORM_TIMEOUT_S:.0f}s.", lang, meta)
        all_findings.extend(parse_svrl(svrl, source_root=root))

    all_findings = attach_explanations(all_findings, lang)
    verdict = Verdict.INVALID if any(f.severity is Severity.FATAL for f in all_findings) else Verdict.VALID
    return ValidationResult(verdict=verdict, meta=meta, findings=tuple(all_findings))
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_pipeline.py -v`
Expected: all PASS. Watch `test_valid_corpus_ubl_is_valid`: if the corpus instance yields fatal findings, inspect them — a wiring bug (wrong XSLT for syntax, double-applied layer) shows up here first. Also run the full suite: `uv run pytest` — everything green.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat: validation pipeline - bytes to explained ValidationResult"
```

---

### Task 10: Conformance harness (KoSIT oracle)

The machine-checked claim "we agree with the official validator". CI-only (pytest marker `conformance`, excluded by default via `addopts`).

**Files:**
- Create: `tests/conformance/__init__.py`, `tests/conformance/test_kosit_agreement.py`
- Test: itself

**Interfaces:**
- Consumes: `pipeline.validate`; corpus in `tests/corpus/instances/`; `tools/get_kosit_validator.sh` (Task 2); vendored `scenarios.xml` in `rules/vendor/kosit-config/`; Java 21 (installed).
- Produces: `make conformance` gate; comparison semantics: **the set of fatal Schematron rule IDs must match exactly per corpus file** (warnings reported as info only — KoSIT report inclusion of warnings varies).

- [ ] **Step 1: Explore the oracle's CLI and report format (discovery step)**

```bash
./tools/get_kosit_validator.sh
SCEN=$(find rules/vendor/kosit-config -name "scenarios.xml" | head -1); echo "$SCEN"
java -jar tools/validator-1.6.2-standalone.jar --help
FIRST=$(ls tests/corpus/instances/*.xml | head -1)
mkdir -p /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/kosit-out
java -jar tools/validator-1.6.2-standalone.jar -s "$SCEN" -r "$(dirname "$SCEN")" \
  -o /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/kosit-out "$FIRST"
ls /tmp/claude-1000/-home-abhishek-workspace-recipt-eu/4cbee011-8525-45f2-ae04-2871403ec3cd/scratchpad/kosit-out
```

Inspect the generated `*-report.xml`: find where failed rule IDs and severities live (the KoSIT report embeds SVRL-derived messages; expect elements carrying `id`/rule attributes). **Write down the XPath you'll parse.** If the report turns out to embed raw SVRL, reuse `svrl.parse_svrl` on the embedded fragment instead of writing a second parser.

- [ ] **Step 2: Write `tests/conformance/test_kosit_agreement.py`**

The parsing helper below targets embedded SVRL (`svrl:failed-assert` anywhere in the report); adjust the extraction XPath to what Step 1 actually found, keeping the test bodies identical.

```python
"""Conformance: our pipeline must agree with the official KoSIT validator
on the set of fatal Schematron rule IDs, for every corpus instance."""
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
SVRL_NS = "http://purl.oclc.org/dsdl/svrl"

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
    subprocess.run(
        ["java", "-jar", str(JAR), "-s", str(scen), "-r", str(scen.parent),
         "-o", str(out), *map(str, files)],
        check=False, capture_output=True, timeout=1800,
    )
    return out


def _oracle_fatal_ids(report_path: Path) -> set[str]:
    tree = etree.parse(str(report_path))
    ids = set()
    for fa in tree.iter(f"{{{SVRL_NS}}}failed-assert"):
        if fa.get("flag") != "warning":
            ids.add(fa.get("id"))
    return ids - {None}


def _our_fatal_ids(xml_path: Path) -> set[str]:
    result = validate(xml_path.read_bytes())
    return {f.rule_id for f in result.findings
            if f.severity is Severity.FATAL and f.rule_id != "XSD"}


@pytest.mark.parametrize("xml_path", sorted(CORPUS.glob("*.xml")), ids=lambda p: p.name)
def test_fatal_rule_agreement(xml_path: Path, kosit_reports: Path):
    candidates = list(kosit_reports.glob(f"{xml_path.stem}*report*.xml"))
    if not candidates:
        pytest.skip(f"oracle produced no report for {xml_path.name}")
    ours, theirs = _our_fatal_ids(xml_path), _oracle_fatal_ids(candidates[0])
    assert ours == theirs, (
        f"divergence on {xml_path.name}: only-ours={ours - theirs} only-oracle={theirs - ours}"
    )
```

- [ ] **Step 3: Run the conformance suite**

Run: `make conformance`
Expected: all corpus files PASS (or skip). **Treat any divergence as a bug in our wiring until proven otherwise** — check: correct XSLT per syntax, XRechnung layer applied when the oracle's scenario applied it, same artefact versions. Fix the pipeline, not the assertion. Document any legitimately accepted difference (e.g., the oracle rejecting a file at scenario-matching stage that we accept as plain EN 16931) as an explicit skip with a comment.

- [ ] **Step 4: Verify default suite still excludes conformance**

Run: `uv run pytest --collect-only -q | tail -3`
Expected: conformance tests not collected (marker excluded by `addopts`).

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "test: conformance harness - fatal-rule agreement with official KoSIT validator"
```

---

### Task 11: Web app — validator page + /validate (HTML + JSON)

**Files:**
- Create: `src/web/main.py`, `src/web/routes.py`, `src/web/templates/base.html`, `src/web/templates/index.html`, `src/web/templates/_results.html`, `src/web/static/style.css`
- Test: `tests/unit/test_web.py`

**Interfaces:**
- Consumes: `pipeline.validate` (only core entry point), `pipeline.DEFAULT_MAX_BYTES`; models enums for rendering.
- Produces (exact):
  - `web.main.create_app() -> FastAPI` and module-level `app = create_app()` (uvicorn target `web.main:app`)
  - Routes: `GET /` (form page), `POST /validate` (form fields: `xml_text: str = ""` optional, `file: UploadFile | None`, `lang: str = "en"` hidden, `xrechnung: str = "auto"` select with values `auto|on|off`) → renders `index.html` with a `result` context var, or returns JSON when the `Accept` header contains `application/json`
  - JSON shape (exact — this is the future API's contract):

```json
{
  "verdict": "invalid",
  "meta": {"source_format": "xml", "syntax": "ubl-invoice", "customization_id": "urn:...",
           "zugferd_profile": null, "xrechnung": true},
  "counts": {"fatal": 2, "warning": 1},
  "findings": [{"rule_id": "BR-02", "severity": "fatal", "message": "...",
                "location": "/Q{...}Invoice[1]", "line": 3,
                "explanation": {"title": "...", "detail": "...", "fix": "..."}}]
}
```

  - Lifespan hook warms the engine at startup (compile both UBL XSLTs + load explanations) so first user request isn't a 30 s compile.
  - Oversize upload → HTTP 200 page/JSON with the `SIZE-LIMIT` error result (never a bare 413 — the explanation IS the product).
  - Statelessness: request handler passes bytes straight to `validate()`; no temp files; no logging of body content.

- [ ] **Step 1: Write failing tests `tests/unit/test_web.py`**

```python
import pytest
from fastapi.testclient import TestClient

from web.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:   # context manager triggers lifespan warmup
        yield c


def test_index_serves_form(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'action="/validate"' in r.text
    assert "<html" in r.text.lower()


def test_validate_xml_paste_html(client, corpus_ubl_invoice_path):
    r = client.post("/validate", data={
        "xml_text": corpus_ubl_invoice_path.read_text(), "lang": "en", "xrechnung": "auto",
    })
    assert r.status_code == 200
    assert "valid" in r.text.lower()


def test_validate_file_upload_json(client, corpus_ubl_invoice_path):
    r = client.post(
        "/validate",
        files={"file": ("invoice.xml", corpus_ubl_invoice_path.read_bytes(), "application/xml")},
        data={"lang": "en", "xrechnung": "auto"},
        headers={"Accept": "application/json"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "valid"
    assert body["meta"]["syntax"] == "ubl-invoice"
    assert body["counts"] == {"fatal": 0, "warning": body["counts"]["warning"]}


def test_validate_garbage_json_shows_explained_error(client):
    r = client.post("/validate", data={"xml_text": "garbage", "lang": "de", "xrechnung": "auto"},
                    headers={"Accept": "application/json"})
    body = r.json()
    assert body["verdict"] == "error"
    assert body["findings"][0]["rule_id"] == "UNKNOWN-FORMAT"
    assert body["findings"][0]["explanation"]["title"]  # localized explanation present


def test_empty_submission_is_friendly(client):
    r = client.post("/validate", data={"lang": "en", "xrechnung": "auto"})
    assert r.status_code == 200
    assert "UNKNOWN-FORMAT" in r.text or "e-invoice" in r.text


def test_oversize_upload_is_explained_not_413(client):
    r = client.post("/validate",
                    files={"file": ("big.xml", b"x" * (10 * 1024 * 1024 + 1), "application/xml")},
                    data={"lang": "en", "xrechnung": "auto"},
                    headers={"Accept": "application/json"})
    assert r.status_code == 200
    assert r.json()["findings"][0]["rule_id"] == "SIZE-LIMIT"
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_web.py -v` — Expected: FAIL, `ModuleNotFoundError: web.main`

- [ ] **Step 3: Implement `src/web/main.py`**

```python
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from einvoice_core.explain import load_explanations
from einvoice_core.rules_registry import load_manifest
from einvoice_core.schematron import get_runner

_STATIC = Path(__file__).parent / "static"

_WARMUP_XML = b'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>'


@asynccontextmanager
async def _lifespan(app: FastAPI):
    load_explanations()
    res = load_manifest()["ubl-invoice"]
    runner = get_runner()
    for xslt in (res.en16931, res.xrechnung):
        runner.run(_WARMUP_XML, xslt)
    yield


def create_app() -> FastAPI:
    from web.routes import router

    app = FastAPI(title="XRechnung & ZUGFeRD Validator", lifespan=_lifespan)
    app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
    app.include_router(router)
    return app


app = create_app()
```

- [ ] **Step 4: Implement `src/web/routes.py`**

```python
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from einvoice_core.models import ValidationResult
from einvoice_core.pipeline import DEFAULT_MAX_BYTES, validate

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _to_json(result: ValidationResult) -> dict:
    return {
        "verdict": result.verdict.value,
        "meta": asdict(result.meta),
        "counts": {"fatal": result.fatal_count, "warning": result.warning_count},
        "findings": [asdict(f) for f in result.findings],
    }


@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"lang": "en", "result": None})


@router.post("/validate")
async def do_validate(
    request: Request,
    xml_text: str = Form(""),
    file: UploadFile | None = None,
    lang: str = Form("en"),
    xrechnung: str = Form("auto"),
):
    if file is not None:
        data = await file.read()
    else:
        data = xml_text.encode("utf-8")
    layer = {"on": True, "off": False}.get(xrechnung)  # "auto" -> None
    result = validate(data, lang=lang, xrechnung=layer, max_bytes=DEFAULT_MAX_BYTES)
    if _wants_json(request):
        return JSONResponse(_to_json(result))
    return templates.TemplateResponse(request, "index.html", {"lang": lang, "result": result})
```

- [ ] **Step 5: Write the templates**

`src/web/templates/base.html`:

```html
<!DOCTYPE html>
<html lang="{{ lang }}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}XRechnung &amp; ZUGFeRD Validator{% endblock %}</title>
  <meta name="description" content="{% block description %}Free validator for XRechnung XML and ZUGFeRD/Factur-X PDF invoices. Official EN 16931 + KoSIT rules, errors explained in plain language.{% endblock %}">
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <header class="site-header">
    <a class="brand" href="/">XRechnung &amp; ZUGFeRD Validator</a>
  </header>
  <main>{% block content %}{% endblock %}</main>
  <footer class="site-footer">
    <p>Invoices are validated in memory and never stored.</p>
  </footer>
</body>
</html>
```

`src/web/templates/index.html`:

```html
{% extends "base.html" %}
{% block content %}
<section class="hero">
  <h1>Validate your XRechnung or ZUGFeRD invoice</h1>
  <p>Paste XML or upload a file. Checked against the official EN 16931 and KoSIT XRechnung 3.0.2 rules — errors explained in plain language.</p>
</section>
<form action="/validate" method="post" enctype="multipart/form-data" class="validator-form">
  <input type="hidden" name="lang" value="{{ lang }}">
  <textarea name="xml_text" rows="10" placeholder="Paste invoice XML here…"></textarea>
  <p class="or">— or —</p>
  <input type="file" name="file" accept=".xml,.pdf,application/xml,text/xml,application/pdf">
  <label>XRechnung rules:
    <select name="xrechnung">
      <option value="auto" selected>Auto-detect</option>
      <option value="on">Force on</option>
      <option value="off">EN 16931 only</option>
    </select>
  </label>
  <button type="submit">Validate</button>
</form>
{% if result %}{% include "_results.html" %}{% endif %}
{% endblock %}
```

`src/web/templates/_results.html`:

```html
<section class="results verdict-{{ result.verdict.value }}">
  <h2>
    {% if result.verdict.value == "valid" %}✓ Valid
    {% elif result.verdict.value == "invalid" %}✗ Invalid — {{ result.fatal_count }} error(s), {{ result.warning_count }} warning(s)
    {% elif result.verdict.value == "unsupported_profile" %}△ Profile not mandate-compliant
    {% else %}! Could not process this file{% endif %}
  </h2>
  <p class="meta">
    {% if result.meta.syntax %}Syntax: {{ result.meta.syntax.value }} ·{% endif %}
    {% if result.meta.zugferd_profile %}ZUGFeRD profile: {{ result.meta.zugferd_profile }} ·{% endif %}
    XRechnung rules: {{ "applied" if result.meta.xrechnung else "not applied" }}
  </p>
  {# fatal first, then warnings — spec requires severity grouping #}
  {% for f in result.findings | sort(attribute="severity.value") %}
  <article class="finding {{ f.severity.value }}">
    <h3><code>{{ f.rule_id }}</code>
      {% if f.explanation %}{{ f.explanation.title }}{% endif %}
      {% if f.line %}<span class="line">line {{ f.line }}</span>{% endif %}
    </h3>
    {% if f.explanation %}
      <p>{{ f.explanation.detail }}</p>
      <p class="fix"><strong>Fix:</strong> {{ f.explanation.fix }}</p>
      <details><summary>Official rule text</summary><p>{{ f.message }}</p></details>
    {% else %}
      <p>{{ f.message }}</p>
    {% endif %}
  </article>
  {% endfor %}
</section>
```

`src/web/static/style.css` (starting point — the implementer may invoke the frontend-design skill for polish; the functional gate is that these classes exist and the page is readable):

```css
:root { --ok:#1a7f37; --bad:#c62828; --warn:#b26a00; --ink:#1c1c1c; --muted:#6b6b6b; }
* { box-sizing: border-box; }
body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--ink);
       margin: 0; line-height: 1.55; }
main, .site-header, .site-footer { max-width: 46rem; margin: 0 auto; padding: 0 1rem; }
.site-header { padding: 1rem; } .brand { font-weight: 700; text-decoration: none; color: var(--ink); }
.hero h1 { font-size: 1.6rem; margin-bottom: .25rem; }
.hero p, .meta, .site-footer { color: var(--muted); }
.validator-form { display: grid; gap: .75rem; margin: 1.5rem 0; }
.validator-form textarea, .validator-form input[type=file] { width: 100%; font-family: monospace; }
.validator-form textarea { padding: .5rem; border: 1px solid #ccc; border-radius: 6px; }
.or { text-align: center; color: var(--muted); margin: 0; }
button { padding: .6rem 1.4rem; border: 0; border-radius: 6px; background: var(--ink);
         color: #fff; font-size: 1rem; cursor: pointer; justify-self: start; }
.results { margin: 2rem 0; padding: 1rem; border-radius: 8px; background: #f6f6f6; }
.results.verdict-valid h2 { color: var(--ok); }
.results.verdict-invalid h2 { color: var(--bad); }
.results.verdict-unsupported_profile h2, .results.verdict-error h2 { color: var(--warn); }
.finding { border-left: 4px solid var(--warn); background: #fff; border-radius: 4px;
           padding: .75rem 1rem; margin: .75rem 0; }
.finding.fatal { border-left-color: var(--bad); }
.finding h3 { margin: 0 0 .5rem; font-size: 1rem; }
.finding .line { float: right; color: var(--muted); font-weight: normal; }
.finding .fix { background: #f0f7f0; padding: .5rem; border-radius: 4px; }
code { font-family: ui-monospace, monospace; background: #eee; padding: .1rem .35rem;
       border-radius: 4px; }
.waitlist { border: 1px solid #ddd; border-radius: 8px; padding: 1rem; margin: 2rem 0; }
.waitlist .ok { color: var(--ok); } .waitlist .err { color: var(--bad); }
.site-footer { padding: 2rem 1rem; font-size: .9rem; }
```

- [ ] **Step 6: Run to verify pass**

Run: `uv run pytest tests/unit/test_web.py -v` — Expected: all PASS (startup warms XSLTs; module-scoped client keeps it to one warmup)

- [ ] **Step 7: Manual smoke**

Run: `make run` then open `http://localhost:8000`, paste a corpus instance, validate; upload a PDF; confirm results render.
Expected: form → results in <3 s after warmup.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "feat: web validator page + /validate with HTML and JSON responses"
```

---

### Task 12: i18n — German mirror, legal pages, hreflang

**Files:**
- Create: `src/web/i18n.py`, `src/web/locales/en.yaml`, `src/web/locales/de.yaml`, `src/web/templates/privacy.html`, `src/web/templates/imprint.html`
- Modify: `src/web/routes.py`, `src/web/templates/base.html`, `src/web/templates/index.html`, `src/web/templates/_results.html`
- Test: `tests/unit/test_i18n.py`

**Interfaces:**
- Consumes: Task 11 routes/templates.
- Produces (exact):
  - `i18n.translate(lang: str, key: str) -> str` — dotted-key lookup into `locales/{lang}.yaml`, falls back to `en`, then to the key itself; `i18n.SUPPORTED = ("en", "de")`
  - Routes added: `GET /de/` (index, lang="de"), `GET /privacy`, `GET /de/privacy`, `GET /imprint`, `GET /de/imprint`. `POST /validate` unchanged (hidden `lang` field carries language).
  - Every page: `<link rel="alternate" hreflang="en|de" href="...">` pair + language toggle link. Language choice also set as cookie `lang` (the only cookie; `SameSite=Lax`).
  - All user-visible strings in templates go through `t(key)` (Jinja global bound per-request to `translate(lang, ·)`).

- [ ] **Step 1: Write failing tests `tests/unit/test_i18n.py`**

```python
import pytest
from fastapi.testclient import TestClient

from web.i18n import translate
from web.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def test_translate_lookup_and_fallbacks():
    assert translate("de", "form.validate_button") == "Prüfen"
    assert translate("en", "form.validate_button") == "Validate"
    assert translate("fr", "form.validate_button") == "Validate"   # fallback en
    assert translate("en", "no.such.key") == "no.such.key"         # fallback key


def test_german_index(client):
    r = client.get("/de/")
    assert r.status_code == 200
    assert 'lang="de"' in r.text
    assert "Prüfen" in r.text


def test_hreflang_pair_on_both_indexes(client):
    for path in ("/", "/de/"):
        r = client.get(path)
        assert 'hreflang="en"' in r.text and 'hreflang="de"' in r.text


def test_legal_pages_exist_in_both_languages(client):
    for path in ("/privacy", "/de/privacy", "/imprint", "/de/imprint"):
        assert client.get(path).status_code == 200


def test_lang_cookie_set(client):
    r = client.get("/de/")
    assert r.cookies.get("lang") == "de"
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_i18n.py -v` — Expected: FAIL, `ModuleNotFoundError: web.i18n`

- [ ] **Step 3: Implement `src/web/i18n.py`**

```python
from functools import lru_cache
from pathlib import Path

import yaml

SUPPORTED = ("en", "de")
_LOCALES_DIR = Path(__file__).parent / "locales"


@lru_cache(maxsize=4)
def _table(lang: str) -> dict:
    path = _LOCALES_DIR / f"{lang}.yaml"
    return yaml.safe_load(path.read_text()) if path.is_file() else {}


def _lookup(table: dict, dotted: str):
    node = table
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


def translate(lang: str, key: str) -> str:
    return _lookup(_table(lang), key) or _lookup(_table("en"), key) or key
```

- [ ] **Step 4: Write the locale files**

`src/web/locales/en.yaml` (complete — every string currently hard-coded in templates moves here):

```yaml
site:
  title: "XRechnung & ZUGFeRD Validator"
  description: "Free validator for XRechnung XML and ZUGFeRD/Factur-X PDF invoices. Official EN 16931 + KoSIT rules, errors explained in plain language."
  never_stored: "Invoices are validated in memory and never stored."
hero:
  heading: "Validate your XRechnung or ZUGFeRD invoice"
  sub: "Paste XML or upload a file. Checked against the official EN 16931 and KoSIT XRechnung 3.0.2 rules — errors explained in plain language."
form:
  paste_placeholder: "Paste invoice XML here…"
  or: "— or —"
  xrechnung_label: "XRechnung rules:"
  auto: "Auto-detect"
  force_on: "Force on"
  en16931_only: "EN 16931 only"
  validate_button: "Validate"
results:
  valid: "Valid"
  invalid: "Invalid"
  unsupported: "Profile not mandate-compliant"
  error: "Could not process this file"
  errors_word: "error(s)"
  warnings_word: "warning(s)"
  fix: "Fix:"
  official_text: "Official rule text"
  line: "line"
  rules_applied: "XRechnung rules applied"
  rules_not_applied: "XRechnung rules not applied"
nav:
  privacy: "Privacy"
  imprint: "Imprint"
  switch_lang: "Deutsch"
```

`src/web/locales/de.yaml` (complete German translations):

```yaml
site:
  title: "XRechnung & ZUGFeRD Validator"
  description: "Kostenloser Validator für XRechnung-XML und ZUGFeRD-/Factur-X-PDF-Rechnungen. Offizielle EN-16931- und KoSIT-Regeln, Fehler verständlich erklärt."
  never_stored: "Rechnungen werden im Arbeitsspeicher geprüft und niemals gespeichert."
hero:
  heading: "XRechnung oder ZUGFeRD-Rechnung prüfen"
  sub: "XML einfügen oder Datei hochladen. Geprüft gegen die offiziellen EN-16931- und KoSIT-XRechnung-3.0.2-Regeln — Fehler verständlich erklärt."
form:
  paste_placeholder: "Rechnungs-XML hier einfügen…"
  or: "— oder —"
  xrechnung_label: "XRechnung-Regeln:"
  auto: "Automatisch erkennen"
  force_on: "Erzwingen"
  en16931_only: "Nur EN 16931"
  validate_button: "Prüfen"
results:
  valid: "Gültig"
  invalid: "Ungültig"
  unsupported: "Profil nicht mandatskonform"
  error: "Datei konnte nicht verarbeitet werden"
  errors_word: "Fehler"
  warnings_word: "Warnung(en)"
  fix: "Lösung:"
  official_text: "Offizieller Regeltext"
  line: "Zeile"
  rules_applied: "XRechnung-Regeln angewendet"
  rules_not_applied: "XRechnung-Regeln nicht angewendet"
nav:
  privacy: "Datenschutz"
  imprint: "Impressum"
  switch_lang: "English"
```

- [ ] **Step 5: Rewire routes and templates**

In `routes.py`: add a helper and the new routes; render every page with `t` in context and set the `lang` cookie.

```python
from web.i18n import translate

def _render(request: Request, template: str, lang: str, **ctx):
    resp = templates.TemplateResponse(
        request, template,
        {"lang": lang, "t": lambda key: translate(lang, key),
         "alt_lang": "de" if lang == "en" else "en", **ctx},
    )
    resp.set_cookie("lang", lang, samesite="lax")
    return resp

@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return _render(request, "index.html", "en", result=None)

@router.get("/de/", response_class=HTMLResponse)
async def index_de(request: Request):
    return _render(request, "index.html", "de", result=None)

@router.get("/privacy", response_class=HTMLResponse)
async def privacy(request: Request):
    return _render(request, "privacy.html", "en")

@router.get("/de/privacy", response_class=HTMLResponse)
async def privacy_de(request: Request):
    return _render(request, "privacy.html", "de")

@router.get("/imprint", response_class=HTMLResponse)
async def imprint(request: Request):
    return _render(request, "imprint.html", "en")

@router.get("/de/imprint", response_class=HTMLResponse)
async def imprint_de(request: Request):
    return _render(request, "imprint.html", "de")
```

Update `do_validate` to use `_render(..., "index.html", lang, result=result)`. Replace every literal string in `base.html`/`index.html`/`_results.html` with `{{ t("...") }}` using the keys above.

For hreflang and the toggle, `_render` computes both language paths from a page slug and passes them to every template. In `routes.py`:

```python
_PAGE_PATHS = {"index": ("/", "/de/"), "privacy": ("/privacy", "/de/privacy"),
               "imprint": ("/imprint", "/de/imprint")}

def _render(request: Request, template: str, lang: str, page: str = "index",
            status_code: int = 200, **ctx):
    en_path, de_path = _PAGE_PATHS[page]
    resp = templates.TemplateResponse(
        request, template,
        {"lang": lang, "t": lambda key: translate(lang, key),
         "en_path": en_path, "de_path": de_path,
         "alt_path": de_path if lang == "en" else en_path, **ctx},
        status_code=status_code,
    )
    resp.set_cookie("lang", lang, samesite="lax")
    return resp
```

In `base.html` `<head>` and nav:

```html
<link rel="alternate" hreflang="en" href="{{ en_path }}">
<link rel="alternate" hreflang="de" href="{{ de_path }}">
```

```html
<nav><a href="{{ alt_path }}">{{ t("nav.switch_lang") }}</a></nav>
```

Footer gains privacy/imprint links (`/privacy` vs `/de/privacy` based on `lang`). The privacy/imprint routes call `_render(request, "privacy.html", lang, page="privacy")` etc.

- [ ] **Step 6: Write the legal pages**

`privacy.html` (extends base; bilingual via `t()` or — simpler and acceptable — two `{% if lang == "de" %}` blocks with full prose): must state, truthfully: invoices processed in memory only, never stored, never logged; waitlist stores email + consent timestamp until deletion requested; the only cookie is the language preference; no analytics; contact email `abhishek.arun.sutar@gmail.com`.

`imprint.html`: name Abhishek Sutar, contact email, service description, and the line `[POSTAL ADDRESS — owner must add before public launch]` — this is user-supplied legal data, not an engineering placeholder; launch is out of scope (spec).

- [ ] **Step 7: Run to verify pass**

Run: `uv run pytest tests/unit/test_i18n.py tests/unit/test_web.py -v`
Expected: all PASS, including the pre-existing Task 11 tests (they assert form/verdict content that survives the `t()` rewrite — fix any string the rewrite broke).

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "feat: EN/DE i18n, /de/ mirror, hreflang, privacy + imprint pages"
```

---

### Task 13: Waitlist capture

**Files:**
- Create: `src/web/waitlist.py`
- Modify: `src/web/routes.py`, `src/web/templates/index.html`, `src/web/templates/_results.html`, locale files
- Test: `tests/unit/test_waitlist.py`

**Interfaces:**
- Consumes: Task 12 `_render`/i18n.
- Produces (exact):
  - `waitlist.init_db(db_path: Path) -> None` — creates table if absent: `signups(id INTEGER PRIMARY KEY, email TEXT NOT NULL, locale TEXT, source TEXT, consent_at TEXT NOT NULL)`
  - `waitlist.add_signup(db_path: Path, email: str, locale: str, source: str) -> None` — raises `ValueError` on invalid email (regex `^[^@\s]+@[^@\s]+\.[^@\s]+$`); `consent_at` = UTC ISO timestamp
  - `waitlist.DB_PATH` — from env `WAITLIST_DB`, default `Path("data") / "waitlist.db"`
  - Route: `POST /waitlist` (form: `email`, `consent` checkbox, `lang`, `source` hidden) → redirect 303 to `/?joined=1` (or `/de/?joined=1`); missing consent or bad email → 422 with friendly page. Waitlist box appears on the results view (source = `"result:<verdict>:<first-rule-id>"`) and in the page footer (source = `"footer"`).

- [ ] **Step 1: Write failing tests `tests/unit/test_waitlist.py`**

```python
import sqlite3

import pytest
from fastapi.testclient import TestClient

import web.waitlist as waitlist
from web.main import create_app


def test_add_signup_roundtrip(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    waitlist.add_signup(db, "dev@example.de", locale="de", source="footer")
    rows = sqlite3.connect(db).execute(
        "SELECT email, locale, source, consent_at FROM signups").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "dev@example.de"
    assert rows[0][3]  # consent timestamp recorded


def test_bad_email_rejected(tmp_path):
    db = tmp_path / "wl.db"
    waitlist.init_db(db)
    with pytest.raises(ValueError):
        waitlist.add_signup(db, "not-an-email", locale="en", source="footer")


def test_waitlist_endpoint(tmp_path, monkeypatch):
    db = tmp_path / "wl.db"
    monkeypatch.setattr(waitlist, "DB_PATH", db)
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={
            "email": "dev@example.com", "consent": "on", "lang": "en", "source": "footer",
        }, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/?joined=1"
        assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM signups").fetchone()[0] == 1


def test_waitlist_requires_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(waitlist, "DB_PATH", tmp_path / "wl.db")
    with TestClient(create_app()) as client:
        r = client.post("/waitlist", data={"email": "dev@example.com", "lang": "en", "source": "footer"})
        assert r.status_code == 422
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/unit/test_waitlist.py -v` — Expected: FAIL, `ModuleNotFoundError: web.waitlist`

- [ ] **Step 3: Implement `src/web/waitlist.py`**

```python
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

DB_PATH = Path(os.environ.get("WAITLIST_DB", "data/waitlist.db"))

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_SCHEMA = """CREATE TABLE IF NOT EXISTS signups (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL,
    locale TEXT,
    source TEXT,
    consent_at TEXT NOT NULL
)"""


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(_SCHEMA)


def add_signup(db_path: Path, email: str, locale: str, source: str) -> None:
    if not _EMAIL.match(email):
        raise ValueError("invalid email address")
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO signups (email, locale, source, consent_at) VALUES (?, ?, ?, ?)",
            (email.strip(), locale, source, datetime.now(UTC).isoformat()),
        )
```

- [ ] **Step 4: Add the route in `routes.py`**

```python
from fastapi.responses import RedirectResponse

import web.waitlist as waitlist


@router.post("/waitlist")
async def join_waitlist(
    request: Request,
    email: str = Form(...),
    consent: str = Form(""),
    lang: str = Form("en"),
    source: str = Form("footer"),
):
    home = "/de/" if lang == "de" else "/"
    if consent != "on":
        return _render(request, "index.html", lang, result=None,
                       waitlist_error=translate(lang, "waitlist.consent_required"),
                       status_code=422)
    try:
        waitlist.add_signup(waitlist.DB_PATH, email, locale=lang, source=source)
    except ValueError:
        return _render(request, "index.html", lang, result=None,
                       waitlist_error=translate(lang, "waitlist.bad_email"),
                       status_code=422)
    return RedirectResponse(url=f"{home}?joined=1", status_code=303)
```

(`_render` already accepts `status_code` — defined in Task 12.) Add the waitlist form partial to `index.html` footer area and after results in `_results.html`:

```html
<aside class="waitlist">
  <h3>{{ t("waitlist.heading") }}</h3>
  <p>{{ t("waitlist.pitch") }}</p>
  {% if request.query_params.get("joined") %}<p class="ok">{{ t("waitlist.joined") }}</p>{% endif %}
  {% if waitlist_error %}<p class="err">{{ waitlist_error }}</p>{% endif %}
  <form action="/waitlist" method="post">
    <input type="hidden" name="lang" value="{{ lang }}">
    <input type="hidden" name="source" value="{{ waitlist_source | default('footer') }}">
    <input type="email" name="email" required placeholder="you@company.com">
    <label><input type="checkbox" name="consent"> {{ t("waitlist.consent") }}</label>
    <button type="submit">{{ t("waitlist.join") }}</button>
  </form>
</aside>
```

In `_results.html` set `{% set waitlist_source = "result:" ~ result.verdict.value ~ ":" ~ (result.findings[0].rule_id if result.findings else "none") %}` before including the aside. Add locale keys (both languages): `waitlist.heading` ("Need to generate compliant invoices?" / "Konforme Rechnungen automatisch erzeugen?"), `waitlist.pitch` ("We're building an API that turns your invoice data into valid XRechnung & ZUGFeRD. Join the waitlist." / "Wir bauen eine API, die Ihre Rechnungsdaten in gültige XRechnung & ZUGFeRD umwandelt. Tragen Sie sich ein."), `waitlist.consent` ("I agree to be contacted about the e-invoicing API." / "Ich bin einverstanden, zur E-Rechnungs-API kontaktiert zu werden."), `waitlist.join` ("Join waitlist" / "Eintragen"), `waitlist.joined` ("Thanks — you're on the list!" / "Danke — Sie stehen auf der Liste!"), `waitlist.consent_required` ("Please tick the consent box." / "Bitte Einwilligung ankreuzen."), `waitlist.bad_email` ("That doesn't look like an email address." / "Das sieht nicht nach einer E-Mail-Adresse aus.").

- [ ] **Step 5: Run to verify pass**

Run: `uv run pytest tests/unit/test_waitlist.py tests/unit/test_web.py tests/unit/test_i18n.py -v` — Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat: API waitlist capture with consent + source context"
```

---

### Task 14: Expand curated explanations to 50 rules

Content task — the moat. Same YAML format and verification discipline as Task 7.

**Files:**
- Modify: `rules/explanations/core.yaml`
- Test: extend `tests/unit/test_explain.py`

**Interfaces:**
- Consumes: Task 7 format; vendored XSLTs as source of truth.
- Produces: ≥50 total curated rule entries (13 seed Schematron + 9 pseudo already exist → ~28 new Schematron entries), each verified against official rule text, full EN+DE.

- [ ] **Step 1: Derive the priority list from evidence, not guesswork**

```bash
uv run python - <<'EOF'
# Tally which rules actually fire when common fields are broken/removed:
# run the pipeline over every corpus instance with a set of systematic
# mutations (drop each direct child of the root once) and count rule hits.
from collections import Counter
from copy import deepcopy
from pathlib import Path
from lxml import etree
from einvoice_core.pipeline import validate

counter = Counter()
for p in sorted(Path("tests/corpus/instances").glob("*.xml")):
    original = p.read_bytes()
    root = etree.fromstring(original)
    for i, child in enumerate(list(root)):
        mutated_root = deepcopy(root)
        mutated_root.remove(list(mutated_root)[i])
        data = etree.tostring(mutated_root, xml_declaration=True, encoding="UTF-8")
        for f in validate(data).findings:
            counter[f.rule_id] += 1
print(counter.most_common(60))
EOF
```

- [ ] **Step 2: Select the new rule set**

Take the top rules from Step 1 that aren't yet curated, and fill remaining slots from these known-common families (verify each exists in the vendored XSLTs per Task 7 Step 1 before writing): `BR-01, BR-03, BR-04, BR-05, BR-06, BR-07, BR-08, BR-09, BR-10, BR-11` (mandatory header fields), `BR-CO-9, BR-CO-16, BR-CO-17, BR-CO-19` (calculations/VAT dates), `BR-S-01..BR-S-10` picks (standard-rate VAT coherence), `BR-DE-2, BR-DE-3, BR-DE-9, BR-DE-13, BR-DE-14, BR-DE-16, BR-DE-17, BR-DE-18, BR-DE-21` (German CIUS), `BR-CL-10, BR-CL-13, BR-CL-17, BR-CL-21, BR-CL-25` (code lists).

- [ ] **Step 3: Write the entries** — same voice as Task 7: title = what's wrong in the user's words; detail = why the rule exists / what it checks; fix = concrete action with the actual element name. EN + DE, both complete. Update the `seeds` list in `test_explain.py` to a generated check instead:

```python
def test_at_least_50_curated_rules_all_bilingual():
    ex = load_explanations()
    assert len(ex) >= 50
    for rule, entry in ex.items():
        for lang in ("en", "de"):
            assert entry.get(lang), f"{rule} missing {lang}"
            for field in ("title", "detail", "fix"):
                assert entry[lang].get(field), f"{rule}/{lang}/{field} empty"
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/unit/test_explain.py -v` — Expected: PASS with ≥50 entries

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "content: expand curated explanations to 50+ rules (EN/DE)"
```

---

### Task 15: Dockerfile, README, final verification

**Files:**
- Create: `deploy/Dockerfile`, `README.md`
- Modify: `Makefile` (add `docker` target)

**Interfaces:**
- Consumes: the whole app.
- Produces: runnable container; documented repo; full verification sweep.

- [ ] **Step 1: Write `deploy/Dockerfile`**

```dockerfile
FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
COPY rules/ rules/
RUN uv sync --frozen --no-dev
ENV WAITLIST_DB=/data/waitlist.db
VOLUME /data
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "web.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Add to `Makefile`:

```makefile
docker:
	docker build -f deploy/Dockerfile -t einvoice-validator .
	docker run --rm -p 8000:8000 einvoice-validator
```

- [ ] **Step 2: Build and smoke-test the container**

```bash
docker build -f deploy/Dockerfile -t einvoice-validator .
docker run -d --rm -p 8000:8000 --name eiv einvoice-validator
sleep 25   # engine warmup
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/
curl -s -X POST http://localhost:8000/validate -H "Accept: application/json" \
  -F "xml_text=<garbage" -F "lang=en" -F "xrechnung=auto" | head -c 200
docker stop eiv
```

Expected: `200` from `/`; JSON with `"verdict": "error"` and rule `PARSE` from the POST.

- [ ] **Step 3: Write `README.md`**

Cover: what this is (one paragraph), architecture sketch (core/rules/web + KoSIT-oracle CI), quickstart (`uv sync`, `make test`, `make run`), conformance (`tools/get_kosit_validator.sh && make conformance`), rule-update procedure (pointer to `rules/VERSIONS.md`), statelessness/GDPR posture, and the pinned artefact versions table.

- [ ] **Step 4: Full verification sweep (verification-before-completion)**

```bash
uv run pytest -v            # entire default suite green
make conformance            # oracle agreement green
make run &                  # manual: validate corpus XML + a ZUGFeRD PDF in browser,
                            # EN + DE pages, waitlist signup lands in SQLite
```

Every claim in the spec's success criteria gets checked here: (1) conformance green, (2) XML + PDF validate <3 s warm, (3) four pages EN+DE, (4) ≥50 curated explanations, (5) waitlist stores signups with consent timestamp.

- [ ] **Step 5: Final commit**

```bash
git add -A
git commit -m "feat: Dockerfile, README, final verification sweep"
```

---

## Post-plan notes

- **Out of scope (per spec):** deployment/launch execution, per-rule SEO pages, email sending, accounts/billing, Peppol, generation API.
- **Execution order is strict** through Task 9 (each consumes the previous); Tasks 10–15 depend on 9 but 12→13 must follow 11, and 14–15 can run any time after 13.
- **When conformance (Task 10) diverges:** the oracle is right until proven otherwise. The two known-legitimate divergence classes are scenario-matching differences (oracle refuses files we validate as plain EN 16931) and warning-level reporting differences — document skips explicitly, never widen the fatal-set assertion.



