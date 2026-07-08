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
