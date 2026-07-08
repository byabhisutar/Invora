# Vendored rule artefacts — pins & update procedure

| Artefact | Version | Source release |
|---|---|---|
| KoSIT XRechnung validator configuration | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/validator-configuration-xrechnung `v2026-01-31` |
| KoSIT test suite (tests/corpus/instances) | XRechnung 3.0.2, release 2026-01-31 | itplr-kosit/xrechnung-testsuite `v2026-01-31` |
| KoSIT validator (CI oracle, tools/, gitignored) | 1.6.2 | itplr-kosit/validator `v1.6.2` |

The KoSIT configuration bundles the EN 16931 Schematron-XSLTs, so the EN 16931
and XRechnung rule layers are guaranteed version-consistent.

## Update procedure (KoSIT publishes ~twice a year)
1. Download the new configuration + test suite releases; replace
   `rules/vendor/kosit-config/` and `tests/corpus/instances/` wholesale.
2. Update `rules/manifest.yaml` paths if the layout moved.
3. Update the pins in this file and in the conformance harness jar version.
4. Run `make test && make conformance` — rule-level agreement with the
   official validator is the merge gate.
