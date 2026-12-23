# E16 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E16 (#18)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/18), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across all 22 E16 work packages (WP01–WP22) using existing security docs, evaluators under `docs/security/`, and ST01/ST02 contract suites.
- **Baseline:** [acceptance.md](acceptance.md) and [docs/security/guide.md](../security/guide.md).

## How the work packages connect

E16 covers threat modeling and security architecture (`WP01`–`WP02`), authentication, authorization, and tenant isolation (`WP03`–`WP05`), minimization, explicit consent, and telemetry privacy (`WP06`–`WP08`), at-rest encryption, transit security, secret management, audit logging, retention, and deletion (`WP09`–`WP14`), supply-chain vulnerability/dependency/SBOM/license/attribution/notice controls (`WP15`–`WP20`), security testing (`WP21`), and incident response (`WP22`).

## Risk 1: interface (trust boundaries, authentication, and encrypted transport)

Risk: unauthenticated collectors, weak transport profiles, or implicit privilege escalation cross trust boundaries between collectors, the API, and storage.

| Control | Deliverable | Test |
| --- | --- | --- |
| Threat model, trust boundaries, authentication, role authorization, and tenant isolation | [docs/security/threat-model.md](../security/threat-model.md), [docs/security/architecture.md](../security/architecture.md), [docs/security/authentication.md](../security/authentication.md), [docs/security/authorization.md](../security/authorization.md), [docs/security/tenant-isolation.md](../security/tenant-isolation.md) | [docs/security/test_threat_model.py](../../docs/security/test_threat_model.py), [docs/security/test_security_architecture.py](../../docs/security/test_security_architecture.py), [docs/security/test_security_authentication.py](../../docs/security/test_security_authentication.py), [docs/security/test_security_authorization.py](../../docs/security/test_security_authorization.py), [docs/security/test_security_tenant_isolation.py](../../docs/security/test_security_tenant_isolation.py) |
| Authenticated encrypted transport, secret lifecycle/rotation, and fail-closed redaction | [docs/security/encryption-transit.md](../security/encryption-transit.md), [docs/security/secrets.md](../security/secrets.md) | [docs/security/test_e16_wp10_require_authenticated_encrypted_network_transpor.py](../../docs/security/test_e16_wp10_require_authenticated_encrypted_network_transpor.py), [docs/security/test_e16_wp11_specify_secret_issuance_storage_and_rotation.py](../../docs/security/test_e16_wp11_specify_secret_issuance_storage_and_rotation.py), [tests/contracts/test_e16_wp10_st02_test_mtls_equivalent_authenticat.py](../../tests/contracts/test_e16_wp10_st02_test_mtls_equivalent_authenticat.py) |

## Risk 2: privacy (minimization, consent, encryption at rest, deletion, and IR)

Risk: passive collectors collect non-allowlisted fields, compute opt-in is inferred, encrypted payloads expose keys, or incident notifications leak tenant/device identifiers.

| Control | Deliverable | Test |
| --- | --- | --- |
| Field allowlist minimization, explicit consent enforcement, and privacy-safe usage telemetry | [docs/security/minimization.md](../security/minimization.md), [docs/security/consent.md](../security/consent.md), [docs/security/telemetry.md](../security/telemetry.md) | [docs/security/test_e16_wp06_publish_a_field_level_collection_and_storage_all.py](../../docs/security/test_e16_wp06_publish_a_field_level_collection_and_storage_all.py), [docs/security/test_e16_wp07_bind_collection_and_execution_to_explicit_consen.py](../../docs/security/test_e16_wp07_bind_collection_and_execution_to_explicit_consen.py), [docs/security/test_e16_wp08_constrain_usage_telemetry_to_privacy_safe_operat.py](../../docs/security/test_e16_wp08_constrain_usage_telemetry_to_privacy_safe_operat.py) |
| At-rest key separation, tamper-evident audit records, retention expiry, and subject deletion | [docs/security/encryption-rest.md](../security/encryption-rest.md), [docs/security/audit.md](../security/audit.md), [docs/security/retention.md](../security/retention.md), [docs/security/deletion.md](../security/deletion.md) | [docs/security/test_e16_wp09_at_rest_encryption_and_keys_by_data_class.py](../../docs/security/test_e16_wp09_at_rest_encryption_and_keys_by_data_class.py), [docs/security/test_e16_wp12_specify_security_audit_records_and_protected_acc.py](../../docs/security/test_e16_wp12_specify_security_audit_records_and_protected_acc.py), [docs/security/test_e16_wp13_enforceable_retention_by_data_class.py](../../docs/security/test_e16_wp13_enforceable_retention_by_data_class.py), [docs/security/test_e16_wp14_specify_subject_deletion_across_storage_and_back.py](../../docs/security/test_e16_wp14_specify_subject_deletion_across_storage_and_back.py) |
| Incident triage SLAs, custody preservation, and channel isolation (`#1208`) | [docs/security/incident-response.md](../security/incident-response.md) | [docs/security/test_e16_wp22_incident_triage_control_and_communication_requir.py](../../docs/security/test_e16_wp22_incident_triage_control_and_communication_requir.py), [tests/contracts/test_e16_wp22_st01_design_incident_decision_matrix.py](../../tests/contracts/test_e16_wp22_st01_design_incident_decision_matrix.py), [tests/contracts/test_e16_wp22_st02_specify_evidence_preservation_re.py](../../tests/contracts/test_e16_wp22_st02_specify_evidence_preservation_re.py) |

## Risk 3: release readiness (supply chain, SBOM, licenses, notices, and security tests)

Risk: releases ship vulnerable/unpinned dependencies, mismatched SBOMs, unapproved licenses, missing third-party notices, or unverified security regressions.

| Control | Deliverable | Test |
| --- | --- | --- |
| Vulnerability scanning, lockfile dependency checking, reproducible SBOM, license gate, attribution, and third-party notices | [docs/security/vulnerability-scanning.md](../security/vulnerability-scanning.md), [docs/security/dependency-scanning.md](../security/dependency-scanning.md), [docs/security/sbom.md](../security/sbom.md), [docs/security/licenses.md](../security/licenses.md), [docs/security/attribution.md](../security/attribution.md), [docs/security/notices.md](../security/notices.md) | [docs/security/test_e16_wp15_artifact_vulnerability_scan_and_triage_gates.py](../../docs/security/test_e16_wp15_artifact_vulnerability_scan_and_triage_gates.py) through [docs/security/test_e16_wp20_assemble_third_party_release_notices.py](../../docs/security/test_e16_wp20_assemble_third_party_release_notices.py) |
| Regression-fixture security verification and evidence separation | [docs/security/security-tests.md](../security/security-tests.md), [docs/security/security-tests-st01.md](../security/security-tests-st01.md) | [docs/security/test_security_acceptance.py](../../docs/security/test_security_acceptance.py), [tests/contracts/test_e16_wp21_st01_map_controls_to_offline_regression_fix.py](../../tests/contracts/test_e16_wp21_st01_map_controls_to_offline_regression_fix.py), [tests/contracts/test_e16_wp21_st02_review_evidence_separation.py](../../tests/contracts/test_e16_wp21_st02_review_evidence_separation.py) |

## Open owner gates (not resolved by offline tests)

- **`#1208` (`UAD-E16-WP22` — Incident response):** Offline controls and tabletop exercises pass (156 tests); awaiting owner acceptance/closure.
- **`6A-SEC` & production crypto/legal gates:** Production KMS/AEAD selection, legal clearance of `review_required` third-party licenses, and human independent security/privacy/licensing release sign-offs (`6A`) remain open owner gates.

## How to re-run

```text
PYTHONPATH=packages pytest -q -p no:cacheprovider docs/security/ tests/contracts/test_e16_*
```
