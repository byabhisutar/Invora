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
             "BR-DE-23-a", "BR-DE-23-b", "XSD", "PARSE", "PDF-NO-XML", "PDF-ENCRYPTED",
             "PDF-CORRUPT", "SIZE-LIMIT", "UNKNOWN-FORMAT",
             "PROFILE-NOT-EN16931", "TIMEOUT", "ENGINE-ERROR"]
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
