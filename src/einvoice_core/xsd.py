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
