# XRechnung / ZUGFeRD Free Validator — Design

**Date:** 2026-07-08
**Status:** Approved (brainstorming session)
**Owner:** Abhishek

## Context

First build of a larger plan: an API-first EU e-invoicing compliance service
(generation, validation, Peppol delivery) sold to EU software companies facing
the German Jan 2027 / Jan 2028 e-invoicing mandates. The plan decomposes into
five separable builds: validation engine, generation API, Peppol delivery,
free SEO tools, commercial shell. This spec covers the first: the **validation
core** wrapped in a **free web validator** for XRechnung and ZUGFeRD/Factur-X.

Why this piece first: it de-risks the hardest technical core (running the
official EN 16931/XRechnung rules), starts SEO compounding immediately as a
lead magnet, and becomes the `/validate` endpoint of the eventual paid API
without rework.

## Decisions made

| Decision | Choice |
|---|---|
| First build | Validation core + free validator web tool |
| Backend | Python |
| Engine | Python + SaxonC-HE (`saxonche`) running official compiled Schematron XSLTs in prod; official KoSIT Java validator as CI-only conformance oracle |
| Input formats v1 | XRechnung XML (UBL + CII syntaxes) and ZUGFeRD/Factur-X PDF upload |
| Error UX | Raw rule output for all findings + hand-curated plain-language explanations and fix hints for the ~50 most commonly failed rules |
| Languages | English + German UI and explanations from day 1 |
| Conversion goal | API waitlist email capture (no accounts, no billing) |
| Persistence | Stateless: invoices processed in memory, never stored; only waitlist emails persist (SQLite) |

## Out of scope for v1

- Invoice **generation** (the paid API) — next build
- Peppol BIS validation profile, Peppol delivery
- Accounts, API keys, billing, dashboard
- Per-rule SEO pages (`/rules/br-de-15`) — the YAML structure enables them later
- Email sending / double-opt-in (add when we actually mail the waitlist)
- Production launch/hosting execution (designed for Hetzner Docker deploy; the
  launch itself is a separate step)
- Poland KSeF, France PDP integration

## Architecture

Two cleanly separated layers:

1. **`core/` — pure validation library.** No web dependencies. Contract:
   bytes in → `ValidationResult` out. Becomes the paid API's engine later.
2. **`web/` — thin FastAPI + Jinja2 app.** Server-rendered HTML (SEO needs
   real pages, no SPA). Calls the library, renders results, captures waitlist.

```
recipt_eu/
├── core/                  # pure Python library
│   ├── detect.py          #   input sniffing: PDF vs UBL XML vs CII XML
│   ├── extract.py         #   ZUGFeRD/Factur-X: embedded XML out of PDF/A-3 (pikepdf)
│   ├── xsd.py             #   XSD validation (UBL 2.1, CII D16B) via lxml
│   ├── schematron.py      #   runs official compiled XSLTs via saxonche
│   ├── svrl.py            #   parses SVRL report → Finding objects
│   ├── explain.py         #   rule ID → curated EN/DE explanation + fix hint
│   └── models.py          #   ValidationResult, Finding, InvoiceMeta
├── rules/                 # vendored official artefacts, version-pinned
│   ├── en16931/           #   EU Schematron-XSLTs (UBL + CII syntaxes)
│   ├── xrechnung/         #   KoSIT CIUS rules (BR-DE-*)
│   ├── xsd/
│   └── explanations/      #   YAML: rule_id → {en, de, fix_en, fix_de}
├── web/                   # FastAPI app
│   ├── routes/            #   GET /, POST /validate, POST /waitlist
│   ├── templates/         #   Jinja2; EN at /, DE at /de/, hreflang paired
│   └── static/
├── tests/
│   ├── unit/
│   ├── corpus/            #   official KoSIT XRechnung test suite fixtures
│   └── conformance/       #   CI-only KoSIT Java validator cross-check
└── deploy/                # Dockerfile (single container + SQLite volume)
```

Key properties:

- **Stateless processing.** Uploads live in memory only; never written to disk
  or logs. GDPR posture stays trivial; "we never store your invoices" is a
  homepage trust claim.
- **Vendored rules.** Official artefacts are pinned in-repo, never fetched at
  runtime. A rule update is a deliberate PR that must pass the conformance
  suite. (Both the EU's EN 16931 artefacts and KoSIT's XRechnung configuration
  ship Schematron pre-compiled to XSLT; the Schematron uses XPath 2.0, which
  lxml cannot run — hence Saxon.)
- **Explanations are content, not code.** YAML per rule, editable without
  touching Python, translatable, and later publishable as SEO pages.
- **Package naming:** the Python package should get a clean name (e.g.
  `einvoice_core`) regardless of the repo directory name. Flag: the directory
  `recipt_eu` misspells "receipt" — decide the public name/domain before
  launch; nothing blocks on it now.

## Validation pipeline (data flow)

Five stages, fail-fast at each:

1. **Intake.** Pasted XML or uploaded file, hard cap 10 MB. PDF magic bytes
   route to extraction; otherwise treated as XML.
2. **Extraction (PDF path).** `pikepdf` opens the PDF; find embedded XML
   attachment (standard names: `factur-x.xml`, `zugferd-invoice.xml`,
   `xrechnung.xml`). Read the ZUGFeRD profile from the XML guideline
   identifier. Profiles BASIC and above are EN 16931-conformant → continue.
   MINIMUM / BASIC-WL are not EN 16931 invoices → report the detected profile,
   confirm the XML was extracted and is well-formed, and explain that this
   profile won't satisfy the mandate; no Schematron stage runs.
3. **Syntax detection + XSD.** Root element determines UBL vs CII. Validate
   against the official XSD first; if schema-invalid, stop and show schema
   errors (Schematron output on schema-invalid XML is unreliable).
4. **Schematron via Saxon.** Run EN 16931 rules for the detected syntax; then,
   if the CustomizationID declares XRechnung (or the user toggles it), the
   KoSIT BR-DE layer. Parse SVRL into `Finding` objects: rule ID, severity
   (fatal/warning), raw message, XPath location, resolved line number in the
   user's document.
5. **Explain + render.** Curated YAML lookup per finding; the ~50 curated
   rules get plain-language explanation + concrete fix in the active language;
   long tail shows raw rule text. Result page: verdict banner, findings
   grouped by severity with document locations. The endpoint returns JSON when
   `Accept: application/json` — free preview of the future paid API.

## Error handling

Failure modes are product moments; each gets a specific friendly message:

- Malformed XML → parse error with line/column.
- PDF with no embedded XML → "plain PDF, not a ZUGFeRD/Factur-X invoice"
  (common real-world confusion; prime waitlist moment).
- Encrypted/corrupt PDF, wrong file type, oversized input → specific messages.
- Unknown CustomizationID → validate EN 16931 core anyway; note which national
  profile was not applied.
- **Hostile input:** DTD resolution and external entities disabled (XXE /
  billion-laughs protection), Saxon runs time-boxed, in-memory processing with
  hard size caps. A free public tool will receive garbage.
- Unexpected exceptions → generic "couldn't process this file"; stack trace
  logged **without** invoice content.

## Web layer

- **`/` Validator page** — paste box + drag-drop; results render on the same
  page. This page is the product and the SEO target.
- **`/de/` German mirror** — full translation, `hreflang` pairing, language
  toggle stored in a preference cookie only (no analytics cookies → no cookie
  banner; itself a trust signal).
- **Privacy + Impressum-style pages** — expected reflexively by German users.
- **Waitlist** — box on results view and footer. POST stores email, timestamp,
  locale, and source context (e.g. "validated ZUGFeRD, 3 BR-DE errors") in
  SQLite, with explicit consent checkbox. No accounts, no email sending in v1.

## Testing

- **Unit tests** per core module (detection, extraction, SVRL parsing,
  explanation lookup), written TDD.
- **Corpus tests:** official KoSIT XRechnung test suite instances (valid and
  deliberately broken) as fixtures; assert our verdict and the specific rule
  IDs flagged.
- **Conformance harness (CI only):** run the official KoSIT Java validator
  over the same corpus; diff rule-level results against ours; divergence fails
  the build. This is the machine-checked answer to "why trust your validator?"
  and the regression net for twice-yearly rule updates.
- **Web tests:** FastAPI TestClient over all routes, including hostile-input
  cases.

## Success criteria

1. Conformance suite green: rule-level agreement with the official KoSIT
   validator across the corpus.
2. A real XRechnung XML and a real ZUGFeRD PDF each validate end-to-end in the
   browser in under 3 seconds.
3. All four pages live in EN + DE.
4. ~50 curated rule explanations written in both languages.
5. Waitlist stores signups with consent flag.

## Risks / notes

- **saxonche packaging:** SaxonC-HE wheels are platform-specific; verify the
  target deploy platform (linux x86_64) early — this is the first
  implementation task's spike.
- **Rule updates:** KoSIT publishes XRechnung configuration updates roughly
  twice a year; the conformance harness is the safety net. Pin versions and
  document the update procedure.
- **ZUGFeRD EXTENDED profile** contains fields beyond EN 16931; v1 validates
  its EN 16931 core and labels the profile detected. Full EXTENDED-specific
  validation is out of scope.
- **France/Factur-X:** identical standard to ZUGFeRD, so French SEO traffic
  works for free, but the UI copy targets the German mandate first per the
  niche-hard strategy.
