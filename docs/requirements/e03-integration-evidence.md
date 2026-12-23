# E03 integration evidence: interface, privacy and release-readiness risks

- **Epic:** [UAD-E03 (#5)](https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery/issues/5), acceptance criterion 2: "Integration evidence resolves interface, privacy and release-readiness risks for this epic."
- **Baseline commit for repository deliverables:** `24d3e0f8a68052d71f7d3b95acf5a255bbaf0fdd` (`main`).
- **Scope:** This note maps interface, privacy, and release-readiness risks across the 17 E03 work packages (WP01–WP17, `#95`–`#111`) and the M2 daemon spike conformance suite. All E03 evidence on `main` is synthetic/offline by design.
- **Baseline:** [acceptance.md](acceptance.md) requires explicit evidence and owner approval before claiming support or thresholds.

## How the work packages connect

All 17 E03 planning specs under [docs/planning/e03/](../planning/e03/interface.md) connect collector plugin discovery ([plugins.md](../planning/e03/plugins.md)), the shared collector contract ([interface.md](../planning/e03/interface.md)), lifecycle/platform abstraction ([lifecycle.md](../planning/e03/lifecycle.md), [platform.md](../planning/e03/platform.md)), hardware/software capability probes, scheduling/resource bounds, offline buffering, authenticated transport, updates/rollback, health reporting, version management, and capability registration into runnable packages under `packages/uad_*` and the cross-language daemon spike in [daemon/cmd/uad-collector/main.go](../../daemon/cmd/uad-collector/main.go).

## Risk 1: interface (collector plugins, capabilities, and daemon spike)

Risk: collector adapters, capability registration, or the M2 daemon spike diverge on schema versions, fail-closed limits, or unsupported platform behavior.

| Control | Deliverable | Test |
| --- | --- | --- |
| Plugin isolation, shared interface, and explicit unknown/unsupported capability reporting | [docs/planning/e03/plugins.md](../planning/e03/plugins.md), [docs/planning/e03/interface.md](../planning/e03/interface.md), [packages/uad_collector_interface/interface.py](../../packages/uad_collector_interface/interface.py) | [tests/contracts/test_e03_wp01_t02_plugins.py](../../tests/contracts/test_e03_wp01_t02_plugins.py), [tests/contracts/test_e03_wp02_t02_interface.py](../../tests/contracts/test_e03_wp02_t02_interface.py) |
| Lifecycle state machine, OS/privilege abstraction, and capability registration | [docs/planning/e03/lifecycle.md](../planning/e03/lifecycle.md), [docs/planning/e03/platform.md](../planning/e03/platform.md), [packages/uad_capability_registration/capability_registration.py](../../packages/uad_capability_registration/capability_registration.py) | [tests/contracts/test_e03_wp03_t02_e03_wp03_t02_lifecycle.py](../../tests/contracts/test_e03_wp03_t02_e03_wp03_t02_lifecycle.py), [tests/contracts/test_e03_wp04_t02_platform.py](../../tests/contracts/test_e03_wp04_t02_platform.py), [tests/contracts/test_e03_wp17_t02_registration.py](../../tests/contracts/test_e03_wp17_t02_registration.py) |
| Hardware and software capability detection with explicit unsupported/denied states | [docs/planning/e03/hardware-detection.md](../planning/e03/hardware-detection.md), [docs/planning/e03/software-detection.md](../planning/e03/software-detection.md) | [tests/contracts/test_e03_wp05_t02_hardware_detection.py](../../tests/contracts/test_e03_wp05_t02_hardware_detection.py), [tests/contracts/test_e03_wp06_t02_software_detection.py](../../tests/contracts/test_e03_wp06_t02_software_detection.py) |
| Cross-language daemon spike conformance against the Python contract suite | [docs/adrs/0004-m2-daemon-spike-evaluation.md](../adrs/0004-m2-daemon-spike-evaluation.md), [daemon/cmd/uad-collector/main.go](../../daemon/cmd/uad-collector/main.go) | [tests/contracts/test_m2_daemon_spike_conformance.py](../../tests/contracts/test_m2_daemon_spike_conformance.py), [tests/contracts/test_m2_daemon_collectors.py](../../tests/contracts/test_m2_daemon_collectors.py) |

## Risk 2: privacy (passive-only discovery, buffering, auth, and transport)

Risk: collectors execute compute workloads, leak credentials/raw payloads in buffers/health reports, or bypass TLS/authentication boundaries.

| Control | Deliverable | Test |
| --- | --- | --- |
| Passive-only scheduling and strict CPU/memory/queue resource bounds | [docs/planning/e03/schedule.md](../planning/e03/schedule.md), [docs/planning/e03/limits.md](../planning/e03/limits.md) | [tests/contracts/test_e03_wp07_t02_schedule.py](../../tests/contracts/test_e03_wp07_t02_schedule.py), [tests/contracts/test_e03_wp08_t02_limits.py](../../tests/contracts/test_e03_wp08_t02_limits.py) |
| Bounded local observation buffering and offline operation without unbounded retention | [docs/planning/e03/buffer.md](../planning/e03/buffer.md), [docs/planning/e03/offline.md](../planning/e03/offline.md), [packages/uad_buffer/observation_buffer.py](../../packages/uad_buffer/observation_buffer.py) | [tests/contracts/test_e03_wp09_t02_buffer.py](../../tests/contracts/test_e03_wp09_t02_buffer.py), [tests/contracts/test_e03_wp10_t02_offline.py](../../tests/contracts/test_e03_wp10_t02_offline.py) |
| Authenticated encrypted transport, collector authentication, and redacted health telemetry | [docs/planning/e03/transport.md](../planning/e03/transport.md), [docs/planning/e03/auth.md](../planning/e03/auth.md), [docs/planning/e03/health.md](../planning/e03/health.md), [packages/uad_agent_authentication/agent_authentication.py](../../packages/uad_agent_authentication/agent_authentication.py) | [tests/contracts/test_e03_wp11_t02_transport.py](../../tests/contracts/test_e03_wp11_t02_transport.py), [tests/contracts/test_e03_wp12_t02_auth.py](../../tests/contracts/test_e03_wp12_t02_auth.py), [tests/contracts/test_e03_wp15_t02_health.py](../../tests/contracts/test_e03_wp15_t02_health.py) |

## Risk 3: release readiness (updates, rollback, version compatibility, and open M2+ gate)

Risk: unverified updates, broken rollbacks, or unapproved daemon runtime language choices reach production distribution.

| Control | Deliverable | Test |
| --- | --- | --- |
| Signed/verified agent updates, atomic rollback, and version negotiation | [docs/planning/e03/updates.md](../planning/e03/updates.md), [docs/planning/e03/rollback.md](../planning/e03/rollback.md), [docs/planning/e03/versions.md](../planning/e03/versions.md), [packages/uad_agent_updates/agent_updates.py](../../packages/uad_agent_updates/agent_updates.py), [packages/uad_agent_rollback/agent_rollback.py](../../packages/uad_agent_rollback/agent_rollback.py) | [tests/contracts/test_e03_wp13_t02_updates.py](../../tests/contracts/test_e03_wp13_t02_updates.py), [tests/contracts/test_e03_wp14_t02_rollback.py](../../tests/contracts/test_e03_wp14_t02_rollback.py), [tests/contracts/test_e03_wp16_t02_versions.py](../../tests/contracts/test_e03_wp16_t02_versions.py) |
| Fail-closed failure boundary suites across all 17 E03 WPs | [docs/planning/e03/](../planning/e03/interface.md) | `tests/contracts/test_e03_wp*_st01_verify_*` |

## Open owner gates (not resolved by offline tests)

- **ADR 0003 M2+ runtime decision ([docs/adrs/0003-open-decisions.md](../adrs/0003-open-decisions.md), [docs/adrs/0004-m2-daemon-spike-evaluation.md](../adrs/0004-m2-daemon-spike-evaluation.md)):** The M2+ endpoint collector daemon runtime language (`needs:decision`, `needs:owner`) remains explicitly behind the M2 kickoff owner gate, including live OS/host F3 qualification and signed reproducible distribution.
- **Native host qualification:** Offline E03 contract suites use synthetic stubs and loopback mocks; real Windows, macOS, and Linux host runs belong to E11/E20 and hardware-discovery-agent F2/F3 qualification.

## How to re-run

```text
PYTHONPATH=packages pytest -q -p no:cacheprovider packages/uad_* tests/contracts/test_e03_* tests/contracts/test_m2_*
```
