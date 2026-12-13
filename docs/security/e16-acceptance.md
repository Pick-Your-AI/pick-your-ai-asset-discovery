# E16 security, privacy, licensing and compliance evidence

[UAD-E16](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/18) tracks 22 work packages under the [M6 release gate](../release/roadmap.md). This index maps the work packages to their repository evidence and records the acceptance status at [8acfb12](https://github.com/Pick-Your-AI/universal-asset-discovery/commit/8acfb12fe761f7c144b06e09ea9ed11160da0e6b) on 2026-12-12.

## Work-package evidence

| Work package | Contract and evidence |
| --- | --- |
| [WP01 Threat modeling](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1139) | [Threat model](threat-model.md) for trust boundaries, flow owners, mitigations and residual risk |
| [WP02 Security architecture](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1140) | [Security architecture](architecture.md) for permitted collector interfaces and storage boundaries |
| [WP03 Authentication security](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1141) | [Authentication](authentication.md) for enrollment lifecycle and sanitized outcomes |
| [WP04 Authorization](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1142) | [Authorization](authorization.md) and [fixture replay](../../tests/contracts/test_e16_wp04_st01_create_permission_matrix.py) for scoped permissions and default denial |
| [WP05 Tenant isolation](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1143) | [Tenant isolation](tenant-isolation.md) for tenant-bound storage, jobs, caches and exports |
| [WP06 Data minimization](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1144) | [Field allowlist](minimization.md) and [catalog projection contract](../../tests/contracts/test_e16_wp06_st02_gate_catalog_projections.py) for data classification and admissible product fields |
| [WP07 Consent enforcement](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1193) | [Consent](consent.md) for passive inventory, separate compute opt-in and withdrawal |
| [WP08 Usage telemetry privacy](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1194) | [Telemetry](telemetry.md) for bounded label sets and independent inventory eligibility |
| [WP09 Encryption at rest](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1195) | [At-rest controls](encryption-rest.md) for store classes, custody and unsupported copies |
| [WP10 Encryption in transit](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1196) | [Transport profiles](encryption-transit.md) for authenticated transport and permitted local exceptions |
| [WP11 Secret management](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1197) | [Secret management](secrets.md) for role and environment custody and sanitized errors |
| [WP12 Audit logging](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1198) | [Audit records](audit.md) for event types, restricted read access and redaction |
| [WP13 Data retention](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1199) | [Retention](retention.md) for class owners, clock rules, expiry and holds |
| [WP14 Data deletion](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1200) | [Deletion](deletion.md) and [restore reconciliation contract](../../tests/contracts/test_e16_wp14_st02_verify_restore_downstream_behavi.py) for receipts, backup classes and legal holds |
| [WP15 Vulnerability scanning](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1201) | [Scan evidence](vulnerability-scanning.md) for artifact binding, coverage and triage |
| [WP16 Dependency scanning](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1202) | [Dependency evidence](dependency-scanning.md) for pinned lock sets, advisory inputs and remediation |
| [WP17 SBOM generation](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1203) | [SBOM](sbom.md) for schema, digest and packaged-component binding |
| [WP18 License compatibility](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1204) | [License intake](licenses.md) and [classification fixture](../../tests/fixtures/security/licenses.json) for explicit holds on missing or conflicting evidence |
| [WP19 Upstream attribution](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1205) | [Attribution](attribution.md) for source revision, derivative status and evidence digests |
| [WP20 Third-party notices](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1206) | [Release notices](notices.md) for scoped distribution obligations and packaged evidence |
| [WP21 Security testing](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1207) | [Defensive acceptance suite](security-tests.md) and [release case mapping](security-tests-st01.md) for six controls and their evidence dispositions |
| [WP22 Incident response requirements](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/1208) | [Incident response](incident-response.md) and [paper exercises](../../tests/fixtures/security/incident-response.json) for ownership, custody, containment, escalation and communications |

GitHub marked 20 work packages complete at readback. WP18 and WP22 had merged implementation and verification evidence and remained open for acceptance. The license record links [#1827](https://github.com/Pick-Your-AI/universal-asset-discovery/pull/1827) and [#2227](https://github.com/Pick-Your-AI/universal-asset-discovery/pull/2227). The incident response record links [#1830](https://github.com/Pick-Your-AI/universal-asset-discovery/pull/1830) and [#2231](https://github.com/Pick-Your-AI/universal-asset-discovery/pull/2231).

## Offline integration verification

Run the documented acceptance file with the intended-behavior selection and the artifact validator from the repository root. The acceptance file's authorization test also exercises an injected store outage, so this scoped replay uses the separate WP04 permission fixture for intended authorization decisions.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=packages \
  pytest -p no:cacheprovider -q docs/security/test_security_acceptance.py \
    -k 'not test_control_authz_permissions'
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=packages \
  pytest -p no:cacheprovider -q \
    tests/contracts/test_e16_wp04_st01_create_permission_matrix.py::test_all_fixture_cases_against_parent_evaluator
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validation/validate_artifacts.py
```

[WP21's first contract suite](../../tests/contracts/test_e16_wp21_st01_map_controls_to_offline_regression_fix.py) links six controls to exact cases in the [E20-WP06 synthetic receipt](../../tests/fixtures/release/e20-wp06/receipt.json). Its [evidence-separation suite](../../tests/contracts/test_e16_wp21_st02_review_evidence_separation.py) checks the distinction between synthetic passes, deferred checks and unsupported claims. Together with the [three-collection contract](../architecture/three-collections.md), these artifacts trace tenant-bound interfaces, source lineage, consent and deletion through the readiness decision.

## Epic and release disposition

Epic acceptance still needs an independent review of the exact evidence and disposition of WP18 and WP22. The [production readiness record](../release/production-readiness.md) reports pending live PostgreSQL restore and tenant isolation evidence, native F3 qualification and compiled binary SBOM evidence. M6 also requires distinct human operational, privacy, provenance, review and release-owner approvals bound to the exact artifacts. The committed synthetic receipt records every human approval as `not_run`.
