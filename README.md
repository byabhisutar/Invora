# XRechnung / ZUGFeRD Validator

A free web validator for German/European e-invoices. It accepts XRechnung XML
(UBL or CII/UN/CEFACT syntax) or a ZUGFeRD/Factur-X PDF, runs the *official*
EN 16931 (CEN) and XRechnung (KoSIT) Schematron rule sets against it — the
same rules the German public-sector invoice-receiving platforms enforce —
and explains every failure in plain English or German, with the concrete XML
element to fix. It is not a reimplementation or approximation of the rules:
the vendored artefacts are the CEN/KoSIT release outputs themselves, and CI
cross-checks every corpus instance against the official KoSIT Java validator
as a conformance oracle (see `tests/conformance/`).

## Architecture

```
src/einvoice_core/   pure validation library — bytes in, ValidationResult out.
                     No FastAPI/Jinja/web imports. Owns: hardened XML
                     parsing (xmlparse.py), format/profile detection
                     (detect.py), XSD validation (xsd.py), the Saxon/
                     Schematron runner + compiled-XSLT cache (schematron.py),
                     SVRL → Finding parsing (svrl.py), rule-ID → localized
                     explanation lookup (explain.py), ZUGFeRD PDF → embedded
                     XML extraction (extract.py), and orchestration
                     (pipeline.py: validate(bytes) -> ValidationResult).

rules/               vendored, version-pinned official rule artefacts.
  vendor/kosit-config/   unzipped KoSIT XRechnung configuration release
                         (bundles the EN 16931 Schematron-XSLTs, so EN 16931
                         and XRechnung layers are version-consistent).
  manifest.yaml          syntax -> {xsd, en16931 xslt, xrechnung xslt} paths.
  explanations/*.yaml    curated plain-language rule explanations, EN+DE.
  VERSIONS.md            pins + update procedure (see below).

src/web/             thin FastAPI + Jinja2 server-rendered UI over the core
                     library: app factory + routes (main.py, routes.py),
                     templates + static CSS, i18n (i18n.py, locales/*.yaml),
                     and the one persistent store, the waitlist (waitlist.py).

tests/conformance/   pytest-marked `conformance` suite: runs the official
                     KoSIT Java validator (tools/, gitignored, fetched on
                     demand) over the full official test corpus
                     (tests/corpus/instances/) and asserts this codebase's
                     verdicts agree with it — the CI oracle for correctness.

deploy/Dockerfile    container packaging for the web app.
```

## Quickstart

```bash
uv sync            # installs runtime + dev dependencies into .venv
make test           # unit suite (pytest, conformance tests excluded by default)
make run            # uvicorn --reload on :8000
```

Then open `http://localhost:8000/` (English) or `http://localhost:8000/de/`
(German).

## Conformance

The unit suite (`make test`) never depends on external tools. Conformance
testing cross-checks this codebase's verdicts against the official KoSIT
Java validator, which is a dev-only tool (gitignored, not a runtime
dependency):

```bash
tools/get_kosit_validator.sh   # downloads tools/validator-1.6.2-standalone.jar (pinned)
make conformance                # uv run pytest -m conformance
```

This is the project's actual correctness gate: rule-level agreement with the
official validator over every instance in the official KoSIT test corpus.

## Updating the vendored rules

KoSIT publishes new XRechnung configuration + test-suite releases roughly
twice a year. The pins and the full update procedure live in
[`rules/VERSIONS.md`](rules/VERSIONS.md) — in short: replace
`rules/vendor/kosit-config/` and `tests/corpus/instances/` wholesale from the
new releases, update `rules/manifest.yaml` if paths moved, update the pins in
`VERSIONS.md` (and the conformance harness jar version), then `make test &&
make conformance` is the merge gate.

## Statelessness & GDPR posture

Invoice bytes are processed entirely in RAM and are **never** written to
disk or to logs, at any point in the pipeline — not the raw upload, not the
extracted XML, not the Schematron/SVRL output. Error messages and log lines
never include invoice content, only rule IDs and structural metadata (e.g.
byte length, parse error line/column). The application holds no database,
cache, or filesystem write path for invoice data; a validation request's
only trace is the HTTP request itself.

The **one** intentional persistent store is the waitlist (SQLite, path from
the `WAITLIST_DB` environment variable, default `data/waitlist.db`), and it
stores exactly four columns: `email`, `locale`, `source`, `consent_at`
(UTC timestamp of consent). No IP address, no user agent, no invoice
content, ever. This matches exactly what the privacy page promises — see
`src/web/waitlist.py` and `src/web/templates/privacy.html`.

## Pinned artefact versions

| Artefact | Version | Source release |
|---|---|---|
| KoSIT XRechnung validator configuration | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/validator-configuration-xrechnung `v2026-01-31` |
| KoSIT test suite (tests/corpus/instances) | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/xrechnung-testsuite `v2026-01-31` |
| KoSIT validator (CI oracle, tools/, gitignored) | 1.6.2 | itplr-kosit/validator `v1.6.2` |
| saxonche (SaxonC-HE, XSLT 3.0 engine) | 13.0.0, pinned exactly | PyPI `saxonche==13.0.0` |

(Kept in sync with [`rules/VERSIONS.md`](rules/VERSIONS.md), which is the
source of truth — update there first if these ever diverge.)

## Container

```bash
make docker    # builds deploy/Dockerfile and runs it on :8000
```

The container never bakes invoice data into an image layer; the only
writable path is the `/data` volume, used solely for the waitlist SQLite
file (`WAITLIST_DB=/data/waitlist.db`).

## Out of scope (by design)

Deployment/launch execution, per-rule SEO pages, transactional email,
accounts/billing, Peppol delivery, and an invoice-generation API are
explicitly out of scope for this build — see
`docs/superpowers/specs/2026-07-08-xrechnung-validator-design.md`.
