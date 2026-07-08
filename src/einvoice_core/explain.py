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
