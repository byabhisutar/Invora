import logging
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

logger = logging.getLogger(__name__)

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

    # Fail fast at XSD: schema-invalid documents are not fed to Schematron.
    # Schematron rules assume a schema-valid document shape, so running them
    # against structurally broken XML can produce misleading or spurious
    # findings. When XSD fails, return only the XSD findings.
    xsd_findings = list(validate_xsd(root, resources.xsd))
    if xsd_findings:
        xsd_findings = attach_explanations(xsd_findings, lang)
        return ValidationResult(verdict=Verdict.INVALID, meta=meta, findings=tuple(xsd_findings))

    all_findings: list[Finding] = []

    canonical = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    xslt_paths = [resources.en16931] + ([resources.xrechnung] if apply_xrechnung else [])
    for xslt_path in xslt_paths:
        try:
            svrl = _run_schematron(canonical, xslt_path)
            all_findings.extend(parse_svrl(svrl, source_root=root))
        except FuturesTimeout:
            return _error("TIMEOUT", f"Rule check exceeded {TRANSFORM_TIMEOUT_S:.0f}s.", lang, meta)
        except Exception:
            logger.exception("Schematron engine failure running %s", xslt_path.name)
            return _error("ENGINE-ERROR", "The rule engine could not process this file.", lang, meta)

    all_findings = attach_explanations(all_findings, lang)
    verdict = Verdict.INVALID if any(f.severity is Severity.FATAL for f in all_findings) else Verdict.VALID
    return ValidationResult(verdict=verdict, meta=meta, findings=tuple(all_findings))
