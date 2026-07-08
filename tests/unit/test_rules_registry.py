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
