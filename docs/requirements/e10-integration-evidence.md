# E10 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E10 (#12)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/12), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across all 24 E10 work packages (WP01–WP24, `#646`–`#649`, `#693`–`#712`) using existing `software_catalog` schemas, fixtures, and contract tests.
- **Baseline:** [acceptance.md](acceptance.md) and [ADR 0001](../adrs/0001-separate-collections.md).

## How the work packages connect

E10 models the shared `software_catalog` across 24 specifications under [docs/planning/software-catalog/](../planning/software-catalog/software-product-catalog.md) and schemas under [schemas/software-catalog/](../../schemas/software-catalog/universal-software-catalog-model/README.md): publishers, products, families, editions, versions, builds, architectures, platform compatibility, package identifiers (PURL/CPE), package managers, dependencies, version constraints, licensing metadata, SPDX integration, aliases, product/version matching, deduplication, EOL/lifecycle, security advisory references, catalog ingestion, verification, and catalog history.

## Risk 1: interface (identifiers, versioning, dependencies, and advisories)

Risk: inconsistent version/constraint evaluation, package-identifier collisions, or unverified security advisory references corrupt software matching or compatibility reporting.

| Control | Deliverable | Test |
| --- | --- | --- |
| Publisher, product, edition, version, build, architecture, and platform compatibility schemas | [docs/planning/software-catalog/publisher-catalog.md](../planning/software-catalog/publisher-catalog.md), [docs/planning/software-catalog/software-product-catalog.md](../planning/software-catalog/software-product-catalog.md), [docs/planning/software-catalog/versions.md](../planning/software-catalog/versions.md), [docs/planning/software-catalog/platform-compatibility.md](../planning/software-catalog/platform-compatibility.md) | `tests/contracts/test_e10_wp01_st01_*` .. `test_e10_wp08_st01_*`, `schemas/software-catalog/**/test_*.py` |
| Package identifiers, package-manager normalization, dependency graphs, and version constraint bounds | [docs/planning/software-catalog/package-manager-support.md](../planning/software-catalog/package-manager-support.md), [docs/planning/software-catalog/version-constraints.md](../planning/software-catalog/version-constraints.md) | `tests/contracts/test_e10_wp09_st01_*` .. `test_e10_wp12_st01_*` |
| Aliases, product/version matching, deduplication, EOL/lifecycle timestamps, advisories, ingestion, verification, and history | [docs/planning/software-catalog/product-matching.md](../planning/software-catalog/product-matching.md), [docs/planning/software-catalog/version-matching.md](../planning/software-catalog/version-matching.md), [docs/planning/software-catalog/security-advisory-references.md](../planning/software-catalog/security-advisory-references.md) | `tests/contracts/test_e10_wp15_st01_*` .. `test_e10_wp24_st01_*` |

## Risk 2: privacy (zero unit/tenant/installation keys in `software_catalog`)

Risk: per-device installation paths, user accounts, `device_id`s, or `tenant_id`s enter `software_catalog` during ingestion or matching.

| Control | Deliverable | Test |
| --- | --- | --- |
| Strict isolation of installation instances in `user_data` and rejection of unit/tenant keys across `software_catalog` schemas | [schemas/software-catalog/universal-software-catalog-model/contract.json](../../schemas/software-catalog/universal-software-catalog-model/contract.json), [docs/architecture/three-collections.md](../architecture/three-collections.md) | [schemas/software-catalog/universal-software-catalog-model/test_software_catalog.py](../../schemas/software-catalog/universal-software-catalog-model/test_software_catalog.py), `tests/contracts/test_e10_*` |
| PostgreSQL `software_catalog` table CHECK constraints and role separation | [database/migrations/consolidated/0004_expand_software_catalog.sql](../../database/migrations/consolidated/0004_expand_software_catalog.sql) | [database/software_catalog/tables/test_software_catalog_tables.py](../../database/software_catalog/tables/test_software_catalog_tables.py) |

## Risk 3: release readiness (SPDX licensing and open legal/PG gates)

Risk: packages with `NOASSERTION` or unresolved license compatibility are promoted without legal review, or PostgreSQL tables drift from schema models.

| Control | Deliverable | Test |
| --- | --- | --- |
| Pinned SPDX license list validation and explicit unresolved/incompatible license gating | [docs/planning/software-catalog/spdx-integration.md](../planning/software-catalog/spdx-integration.md), [schemas/software-catalog/spdx-integration/spdx_integration.py](../../schemas/software-catalog/spdx-integration/spdx_integration.py) | [schemas/software-catalog/spdx-integration/test_spdx_integration.py](../../schemas/software-catalog/spdx-integration/test_spdx_integration.py), `tests/contracts/test_e10_wp13_st01_*`, `tests/contracts/test_e10_wp14_st01_*` |

## Open owner gates (not resolved by offline tests)

- **Legal license clearance:** Software entries with `NOASSERTION` or `review_required` licensing dispositions remain gated on legal/owner review rather than automated SPDX parsing alone.
- **ADR 0003 `5A` seed & live PostgreSQL verification:** Initial human-curated software catalog seeding and live PostgreSQL 16 verification beyond synthetic fixtures remain open owner gates.

## How to re-run

```text
PYTHONPATH=packages pytest -q -p no:cacheprovider schemas/software-catalog/ tests/contracts/test_e10_*
```
