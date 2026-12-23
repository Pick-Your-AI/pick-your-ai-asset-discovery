# E07 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E07 (#9)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/9), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across all 20 E07 work packages (WP01–WP20, `#474`–`#490`, `#501`–`#503`). All E07 contract evidence is synthetic/offline; live PostgreSQL DDL/RLS and runtime API gates are referenced explicitly below.
- **Baseline:** [acceptance.md](acceptance.md) and [ADR 0001](../adrs/0001-separate-collections.md).

## How the work packages connect

The 20 tenant-device specifications under [docs/planning/tenant-device/](../planning/tenant-device/organization-and-tenant-model.md) pair with executable reference models under [schemas/user-data/](../../schemas/user-data/user-data-collection-model/README.md) and synthetic fixtures under `tests/fixtures/uad/tenant-device/`. Together they enforce strict tenant-scoped `user_data` ownership from identity/enrollment through observation capture, consent, access/export/correction/deletion, retention, history, and audit logging.

## Risk 1: interface (identity, enrollment, observations, and history)

Risk: tenant/device identity collisions, unverified enrollment states, or mutable history overwrite source provenance.

| Control | Deliverable | Test |
| --- | --- | --- |
| Opaque principal identity, tenant isolation model, and user accounts | [docs/planning/tenant-device/user-identity-model.md](../planning/tenant-device/user-identity-model.md), [docs/planning/tenant-device/organization-and-tenant-model.md](../planning/tenant-device/organization-and-tenant-model.md), [docs/planning/tenant-device/user-accounts.md](../planning/tenant-device/user-accounts.md) | [tests/contracts/test_e07_wp01_st01_user_identity_model_json.py](../../tests/contracts/test_e07_wp01_st01_user_identity_model_json.py), [tests/contracts/test_e07_wp02_st01_organization_and_tenant_model_json.py](../../tests/contracts/test_e07_wp02_st01_organization_and_tenant_model_json.py), [tests/contracts/test_e07_wp03_st01_user_accounts_json.py](../../tests/contracts/test_e07_wp03_st01_user_accounts_json.py) |
| Device enrollment, registration, tenant-scoped UUID generation, associations, and shared devices | [docs/planning/tenant-device/device-enrollment.md](../planning/tenant-device/device-enrollment.md), [docs/planning/tenant-device/device-registration.md](../planning/tenant-device/device-registration.md), [docs/planning/tenant-device/device-uuid-generation.md](../planning/tenant-device/device-uuid-generation.md), [docs/planning/tenant-device/user-device-association.md](../planning/tenant-device/user-device-association.md), [docs/planning/tenant-device/shared-device-support.md](../planning/tenant-device/shared-device-support.md) | [tests/contracts/test_e07_wp04_st01_device_enrollment_json.py](../../tests/contracts/test_e07_wp04_st01_device_enrollment_json.py) through [tests/contracts/test_e07_wp08_st01_shared_device_support_json.py](../../tests/contracts/test_e07_wp08_st01_shared_device_support_json.py) |
| Device, hardware, and software-installation observations preserving raw lineage and append-only history | [docs/planning/tenant-device/device-observations.md](../planning/tenant-device/device-observations.md), [docs/planning/tenant-device/hardware-observations.md](../planning/tenant-device/hardware-observations.md), [docs/planning/tenant-device/software-installation-observations.md](../planning/tenant-device/software-installation-observations.md), [docs/planning/tenant-device/historical-device-records.md](../planning/tenant-device/historical-device-records.md) | [tests/contracts/test_e07_wp09_st01_device_observations_json.py](../../tests/contracts/test_e07_wp09_st01_device_observations_json.py), [tests/contracts/test_e07_wp10_st01_hardware_observations_json.py](../../tests/contracts/test_e07_wp10_st01_hardware_observations_json.py), [tests/contracts/test_e07_wp11_st01_software_installation_observations_json.py](../../tests/contracts/test_e07_wp11_st01_software_installation_observations_json.py), [tests/contracts/test_e07_wp19_st01_historical_device_records_json.py](../../tests/contracts/test_e07_wp19_st01_historical_device_records_json.py) |

## Risk 2: privacy (consent, minimization, access, export, deletion, and retention)

Risk: passive discovery implies compute consent, cross-tenant exports leak raw payloads, or deletion/retention violate legal holds.

| Control | Deliverable | Test |
| --- | --- | --- |
| Explicit consent separated from passive discovery; privacy-safe usage telemetry | [docs/planning/tenant-device/consent-management.md](../planning/tenant-device/consent-management.md), [docs/planning/tenant-device/usage-telemetry.md](../planning/tenant-device/usage-telemetry.md) | [tests/contracts/test_e07_wp13_st01_consent_management_json.py](../../tests/contracts/test_e07_wp13_st01_consent_management_json.py), [tests/contracts/test_e07_wp12_st01_usage_telemetry_json.py](../../tests/contracts/test_e07_wp12_st01_usage_telemetry_json.py) |
| Subject access, export, correction, and deletion bounded to tenant & active association | [docs/planning/tenant-device/user-data-access.md](../planning/tenant-device/user-data-access.md), [docs/planning/tenant-device/user-data-export.md](../planning/tenant-device/user-data-export.md), [docs/planning/tenant-device/user-data-correction.md](../planning/tenant-device/user-data-correction.md), [docs/planning/tenant-device/user-data-deletion.md](../planning/tenant-device/user-data-deletion.md) | [tests/contracts/test_e07_wp14_st01_user_data_access_json.py](../../tests/contracts/test_e07_wp14_st01_user_data_access_json.py) through [tests/contracts/test_e07_wp17_st01_user_data_deletion_json.py](../../tests/contracts/test_e07_wp17_st01_user_data_deletion_json.py) |
| Retention schedules with legal-hold precedence and tamper-evident audit logging | [docs/planning/tenant-device/retention-management.md](../planning/tenant-device/retention-management.md), [docs/planning/tenant-device/audit-logging.md](../planning/tenant-device/audit-logging.md) | [tests/contracts/test_e07_wp18_st01_retention_management_json.py](../../tests/contracts/test_e07_wp18_st01_retention_management_json.py), [tests/contracts/test_e07_wp20_st01_audit_logging_json.py](../../tests/contracts/test_e07_wp20_st01_audit_logging_json.py) |

## Risk 3: release readiness (schema/API/retention convergence)

Risk: domain planning assumptions drift from deployed PostgreSQL 16 DDL, runtime HTTP enforcement, or unresolved ADR 0003 retention policies.

| Control | Deliverable | Test |
| --- | --- | --- |
| Three-collection schema parity and tenant isolation | [schemas/user-data/user-data-collection-model/user_data.sql](../../schemas/user-data/user-data-collection-model/user_data.sql), [schemas/user-data/organization-and-tenant-model/organization_and_tenant.sql](../../schemas/user-data/organization-and-tenant-model/organization_and_tenant.sql) | `schemas/user-data/**/test_*.py` |

## Open owner gates (not resolved by offline tests)

- **Rollup-closed WP acceptance:** All 20 E07 work packages were closed via a 2026-12-08 parent rollup and await individual owner acceptance (`needs:owner`, `needs:verification`).
- **Identity, retention, and DDL gates:** Opaque principal ID migration alignment (`user-identity-model.md`), ADR 0003 `4A` numeric retention durations and governing consent purposes, and live PostgreSQL 16 RLS/API runtime verification remain open owner/implementation gates tracked in E13, E14, and E16.

## How to re-run

```text
PYTHONPATH=packages pytest -q -p no:cacheprovider schemas/user-data/ tests/contracts/test_e07_*
```
