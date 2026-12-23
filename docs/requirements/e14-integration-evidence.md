# E14 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E14 (#16)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/16), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across all 18 E14 work packages (WP01–WP18) using existing PostgreSQL DDL, contracts under `docs/architecture/contracts/e14-*`, and `database/` verification suites.
- **Baseline:** [acceptance.md](acceptance.md) and [ADR 0001](../adrs/0001-separate-collections.md).

## How the work packages connect

E14 implements the three isolated PostgreSQL 16 schemas (`user_data`, `hardware_catalog`, `software_catalog`) in consolidated migrations [database/migrations/consolidated/](../../database/migrations/consolidated/verify_consolidated.py) (`0000`–`0012`), linking storage ownership (`WP01`), domain tables (`WP02`–`WP04`), migration releases (`WP05`), invariants (`WP06`), indexing/history/partitioning/query-plans/search (`WP07`–`WP11`), encrypted raw observations (`WP12`), catalog updates (`WP13`), retention (`WP14`), backup/restore/DR (`WP15`–`WP17`), and data consistency testing (`WP18`).

## Risk 1: interface (schema boundaries, migrations, and bitemporal history)

Risk: cross-schema foreign keys, unnumbered/out-of-order DDL, or broken bitemporal history supersession corrupt storage isolation or read consistency.

| Control | Deliverable | Test |
| --- | --- | --- |
| Three-schema separation, zero cross-schema foreign keys, and 13 least-privilege NOLOGIN roles | [docs/architecture/contracts/e14-01-architecture-storage.md](../architecture/contracts/e14-01-architecture-storage.md), [database/migrations/consolidated/0000_bootstrap.sql](../../database/migrations/consolidated/0000_bootstrap.sql), [0001_expand_core_storage.sql](../../database/migrations/consolidated/0001_expand_core_storage.sql) | [database/architecture/storage/test_storage.py](../../database/architecture/storage/test_storage.py), [database/migrations/consolidated/test_consolidated_migrations.py](../../database/migrations/consolidated/test_consolidated_migrations.py) |
| DDL event-trigger invariant guard, finite timestamp checks, and ENUM prohibition | [docs/architecture/contracts/e14-06-constraints-invariants.md](../architecture/contracts/e14-06-constraints-invariants.md), [0012_expand_invariants.sql](../../database/migrations/consolidated/0012_expand_invariants.sql) | [database/constraints/invariants/test_db_invariants.py](../../database/constraints/invariants/test_db_invariants.py), [database/migrations/consolidated/verify_consolidated.py](../../database/migrations/consolidated/verify_consolidated.py) |
| Expand/contract forward+rollback migrations, bitemporal history, monthly partitions, and query plans | [docs/architecture/contracts/e14-05-migrate-releases.md](../architecture/contracts/e14-05-migrate-releases.md), [e14-08-history-records.md](../architecture/contracts/e14-08-history-records.md), [e14-09-partition-observations.md](../architecture/contracts/e14-09-partition-observations.md) | [database/migrate/releases/test_migrate.py](../../database/migrate/releases/test_migrate.py), [database/history/records/test_db_history_records.py](../../database/history/records/test_db_history_records.py), [database/partition/observations/test_db_partition_observations.py](../../database/partition/observations/test_db_partition_observations.py) |

## Risk 2: privacy (forced RLS, encrypted raw envelopes, and retention)

Risk: cross-tenant queries succeed without `uad.tenant_id`, raw observation payloads leak unencrypted, or retention/restore promotes expired/deleted records.

| Control | Deliverable | Test |
| --- | --- | --- |
| Forced RLS (`uad.tenant_id`) on every `user_data` table and zero unit columns in catalog schemas | [docs/architecture/contracts/e14-02-user_data-tables.md](../architecture/contracts/e14-02-user_data-tables.md), [e14-03-hardware_catalog-tables.md](../architecture/contracts/e14-03-hardware_catalog-tables.md), [e14-04-software_catalog-tables.md](../architecture/contracts/e14-04-software_catalog-tables.md) | [database/architecture/storage/verify_storage.py](../../database/architecture/storage/verify_storage.py), [tests/contracts/test_e14_wp02_st01_user_data_schema.py](../../tests/contracts/test_e14_wp02_st01_user_data_schema.py) |
| Append-only encrypted raw envelopes (`raw_observations`), intake allowlist, and redaction hook | [docs/architecture/contracts/e14-12-raw-observations.md](../architecture/contracts/e14-12-raw-observations.md), [database/raw_observations/raw_observations.py](../../database/raw_observations/raw_observations.py) | [database/raw_observations/test_raw_observations.py](../../database/raw_observations/test_raw_observations.py), [tests/contracts/test_e14_wp12_st01_raw_observation_storage.py](../../tests/contracts/test_e14_wp12_st01_raw_observation_storage.py) |
| Fail-closed retention decision engine, legal-hold precedence, tombstones, and restore reconciliation | [docs/architecture/contracts/e14-14-retention-policy.md](../architecture/contracts/e14-14-retention-policy.md), [database/retention/retention_policy.py](../../database/retention/retention_policy.py), [database/retention/policy/retention_decision.sql](../../database/retention/policy/retention_decision.sql) | [database/retention/test_retention_policy.py](../../database/retention/test_retention_policy.py), [tests/contracts/uad/e14/retention/policy/test_e14_wp14_retention_decision_contract.py](../../tests/contracts/uad/e14/retention/policy/test_e14_wp14_retention_decision_contract.py) |

## Risk 3: release readiness (backup, restore, DR, and consistency verification)

Risk: backup/restore procedures fail under isolated roles or violate consistency invariants after recovery.

| Control | Deliverable | Test |
| --- | --- | --- |
| Least-privilege `uad_backup_reader`, restore reconciliation, DR drills, and consistency checks | [docs/architecture/contracts/e14-15-backup-strategy.md](../architecture/contracts/e14-15-backup-strategy.md), [e14-16-restore-procedure.md](../architecture/contracts/e14-16-restore-procedure.md), [e14-17-recovery-exercise.md](../architecture/contracts/e14-17-recovery-exercise.md), [e14-18-testing-consistency.md](../architecture/contracts/e14-18-testing-consistency.md) | [database/backup/strategy/test_db_backup_strategy.py](../../database/backup/strategy/test_db_backup_strategy.py), [database/recovery/exercise/test_db_recovery_exercise.py](../../database/recovery/exercise/test_db_recovery_exercise.py), [database/migrations/consolidated/test_alpha_live_lab_dr_live.py](../../database/migrations/consolidated/test_alpha_live_lab_dr_live.py) |

## Open owner gates (not resolved by offline tests)

- **`#1012` (`UAD-E14-WP12` — Raw observation storage):** Production AEAD library & KMS selection (`InsecureTestCipher` is test-only), grant issuance authorization model, and empirical validation of the provisional `1 MiB` payload bound remain open owner/architecture decisions.
- **`#1065` (`UAD-E14-WP14` — Retention policies):** ADR 0003 `4A` per-tenant numeric TTL durations, legal-hold placement/release authorization, governing consent purposes, and the transactional deletion worker follow-up (`retention_worker.sql` / `retention_worker.py`) track remaining closure items.
- **Live PostgreSQL 16 lane:** `database/` live PG16 suites execute only in `.github/workflows/postgres-verify.yml` (or when `UAD_TEST_PG_DSN` / `UAD_TEST_PG_CONTAINER` is set); offline runs skip live DB checks without claiming live pass.

## How to re-run

```text
python3 -B database/migrations/consolidated/verify_consolidated.py
PYTHONPATH=packages pytest -q -p no:cacheprovider database/ tests/contracts/test_e14_* tests/contracts/uad/e14/
```
