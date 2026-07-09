from einvoice_core.explain import attach_explanations, load_explanations
from einvoice_core.models import Finding, Severity


def _f(rule_id: str) -> Finding:
    return Finding(rule_id=rule_id, severity=Severity.FATAL, message="raw text")


def test_loads_and_merges_yaml_files():
    ex = load_explanations()
    assert "BR-02" in ex          # from core.yaml
    assert "PDF-NO-XML" in ex     # from errors.yaml


def test_at_least_50_curated_rules_all_bilingual():
    ex = load_explanations()
    assert len(ex) >= 50
    for rule, entry in ex.items():
        for lang in ("en", "de"):
            assert entry.get(lang), f"{rule} missing {lang}"
            for field in ("title", "detail", "fix"):
                assert entry[lang].get(field), f"{rule}/{lang}/{field} empty"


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
