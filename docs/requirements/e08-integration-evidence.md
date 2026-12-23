# E08 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E08 (#10)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/10), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across all 27 E08 work packages (WP01–WP27, `#557`–`#583`) using existing hardware catalog schemas, matching/verification packages, and contract tests.
- **Baseline:** [acceptance.md](acceptance.md) and [ADR 0001](../adrs/0001-separate-collections.md).

## How the work packages connect

E08 builds the shared `hardware_catalog` independently of tenant `user_data`: taxonomy, manufacturers, product families, models, SKUs, generations, revisions, component sub-catalogs (CPU, GPU, memory, storage, motherboard, network, peripheral), firmware/PCI/USB/SMBIOS identifiers, aliases, and specifications feed into ingestion (`WP21`), matching (`WP22`), revision confidence (`WP23`), deduplication (`WP24`), corrections (`WP25`), verification (`WP26`), and catalog history (`WP27`).

## Risk 1: interface (taxonomy, identifiers, matching, and revision confidence)

Risk: ambiguous hardware identifiers (PCI/USB/SMBIOS), unverified aliases, or low-confidence matches merge distinct revisions or fabricate hardware specifications.

| Control | Deliverable | Test |
| --- | --- | --- |
| Hardware taxonomy, hierarchy (manufacturer -> family -> model -> SKU -> generation -> revision), and component schemas | [docs/planning/hardware-catalog/hardware-taxonomy.md](../planning/hardware-catalog/hardware-taxonomy.md), [docs/planning/hardware-catalog/hardware-revisions.md](../planning/hardware-catalog/hardware-revisions.md), [schemas/hardware-catalog/hardware-taxonomy/taxonomy.v1.json](../../schemas/hardware-catalog/hardware-taxonomy/taxonomy.v1.json) | `tests/contracts/test_e08_wp01_st01_*` .. `test_e08_wp20_st01_*`, `schemas/hardware-catalog/**/test_*.py` |
| Deterministic PCI, USB, SMBIOS, and firmware identifier normalization and alias collision guards | [docs/planning/hardware-catalog/pci-identifiers.md](../planning/hardware-catalog/pci-identifiers.md), [docs/planning/hardware-catalog/usb-identifiers.md](../planning/hardware-catalog/usb-identifiers.md), [docs/planning/hardware-catalog/smbios-identification.md](../planning/hardware-catalog/smbios-identification.md), [docs/planning/hardware-catalog/hardware-aliases.md](../planning/hardware-catalog/hardware-aliases.md) | [tests/contracts/test_e08_wp15_st01_firmware_identification_json.py](../../tests/contracts/test_e08_wp15_st01_firmware_identification_json.py) through [tests/contracts/test_e08_wp19_st01_hardware_aliases_json.py](../../tests/contracts/test_e08_wp19_st01_hardware_aliases_json.py) |
| Matching, revision confidence, deduplication, corrections, verification, and bitemporal catalog history | [docs/planning/hardware-catalog/catalog-matching.md](../planning/hardware-catalog/catalog-matching.md), [docs/planning/hardware-catalog/revision-confidence.md](../planning/hardware-catalog/revision-confidence.md), [docs/planning/hardware-catalog/catalog-verification.md](../planning/hardware-catalog/catalog-verification.md), [docs/planning/hardware-catalog/catalog-history.md](../planning/hardware-catalog/catalog-history.md) | [tests/contracts/test_e08_wp22_st01_catalog_matching_json.py](../../tests/contracts/test_e08_wp22_st01_catalog_matching_json.py) through `test_e08_wp27_st01_*`, `packages/uad_hardware_catalog_*/` |

## Risk 2: privacy (zero unit identifiers in `hardware_catalog`)

Risk: device serial numbers, `device_id`s, `tenant_id`s, or raw collector payloads leak into shared hardware catalog ingestion, corrections, or history.

| Control | Deliverable | Test |
| --- | --- | --- |
| Fail-closed rejection of `serial_number`, `device_id`, `tenant_id`, and `raw_payload` in catalog ingestion, matching, and verification | [docs/planning/hardware-catalog/catalog-ingestion.md](../planning/hardware-catalog/catalog-ingestion.md), [docs/planning/hardware-catalog/catalog-verification.md](../planning/hardware-catalog/catalog-verification.md), [schemas/hardware-catalog/catalog-ingestion/](../../schemas/hardware-catalog/catalog-ingestion/README.md) | [tests/contracts/test_e08_wp21_st01_catalog_ingestion_json.py](../../tests/contracts/test_e08_wp21_st01_catalog_ingestion_json.py), [tests/contracts/test_e08_wp26_st01_catalog_verification_json.py](../../tests/contracts/test_e08_wp26_st01_catalog_verification_json.py), `schemas/hardware-catalog/catalog-ingestion/` |
| PostgreSQL `hardware_catalog` table CHECK constraints and role separation | [database/migrations/consolidated/0003_expand_hardware_catalog.sql](../../database/migrations/consolidated/0003_expand_hardware_catalog.sql) | [database/hardware_catalog/tables/test_hardware_catalog_tables.py](../../database/hardware_catalog/tables/test_hardware_catalog_tables.py) |

## Risk 3: release readiness (rights-cleared seed and open WP acceptance)

Risk: unapproved or unattributed catalog records enter shared distribution before ADR 0003 `5A` review.

| Control | Deliverable | Test |
| --- | --- | --- |
| Source provenance locator and license gate per catalog entry; unknown/unapproved licenses quarantined | [docs/planning/hardware-catalog/catalog-ingestion.md](../planning/hardware-catalog/catalog-ingestion.md), [docs/planning/hardware-catalog/catalog-verification.md](../planning/hardware-catalog/catalog-verification.md) | [tests/contracts/test_e08_wp21_st01_catalog_ingestion_json.py](../../tests/contracts/test_e08_wp21_st01_catalog_ingestion_json.py), [tests/contracts/test_e08_wp26_st01_catalog_verification_json.py](../../tests/contracts/test_e08_wp26_st01_catalog_verification_json.py) |

## Open owner gates (not resolved by offline tests)

- **ADR 0003 `5A` initial catalog seed ([docs/adrs/0003-open-decisions.md](../adrs/0003-open-decisions.md)):** Curated human-verified, rights-cleared initial CPU/GPU seed data requires owner confirmation before replacing synthetic CI seed fixtures.
- **Open WP acceptance:** Sibling open features [#577](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/577) (`UAD-E08-WP21`) and [#582](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/582) (`UAD-E08-WP26`) pass offline contract verification and await owner acceptance/closure.

## How to re-run

```text
PYTHONPATH=packages pytest -q -p no:cacheprovider schemas/hardware-catalog/ packages/uad_hardware_* tests/contracts/test_e08_*
```
