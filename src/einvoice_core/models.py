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
