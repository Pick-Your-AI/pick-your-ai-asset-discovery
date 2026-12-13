# Collector framework and agent runtime

[UAD-E03](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/5)
tracks the collector and agent runtime contracts for
[M0 Foundation and Architecture](../../docs/release/roadmap.md). The
`uad_*` packages contain the Python 3.12+ reference implementations.
Collector output targets `user_data` and preserves source lineage. Passive
discovery keeps compute opt-in disabled.

| Work package | Contract and verification guide |
| --- | --- |
| WP01 | [Collector plugin architecture](../../docs/planning/e03/plugins.md) |
| WP02 | [Common collector interface](../../docs/planning/e03/interface.md) |
| WP03 | [Agent lifecycle](../../docs/planning/e03/lifecycle.md) |
| WP04 | [Platform abstraction](../../docs/planning/e03/platform.md) |
| WP05 | [Hardware capability detection](../../docs/planning/e03/hardware-detection.md) |
| WP06 | [Software capability detection](../../docs/planning/e03/software-detection.md) |
| WP07 | [Collector scheduling](../../docs/planning/e03/schedule.md) |
| WP08 | [Resource controls](../../docs/planning/e03/limits.md) |
| WP09 | [Local observation buffering](../../docs/planning/e03/buffer.md) |
| WP10 | [Offline operation](../../docs/planning/e03/offline.md) |
| WP11 | [Secure transport](../../docs/planning/e03/transport.md) |
| WP12 | [Authentication](../../docs/planning/e03/auth.md) |
| WP13 | [Agent updates](../../docs/planning/e03/updates.md) |
| WP14 | [Agent rollback](../../docs/planning/e03/rollback.md) |
| WP15 | [Agent health reporting](../../docs/planning/e03/health.md) |
| WP16 | [Collector version management](../../docs/planning/e03/versions.md) |
| WP17 | [Capability registration](../../docs/planning/e03/registration.md) |

## Offline fixture replay

Use a network-isolated checkout with Python 3.12+ and pytest. From the
repository root, verify the reference imports and replay the E03 fixtures.

```bash
PYTHONPATH=packages python3 -B -c 'import uad_runtime, uad_collector_interface'
PYTHONPATH=packages python3 -B -m pytest -p no:cacheprovider -q \
  tests/contracts/test_e03_wp0*.py tests/contracts/test_e03_wp10_*.py \
  tests/contracts/test_e03_wp1[2-7]_*.py
```

Check WP11 policy metadata with these tests. The [secure transport guide](../../docs/planning/e03/transport.md)
documents the separate synthetic TLS handshake replay.

```bash
PYTHONPATH=packages python3 -B -m pytest -p no:cacheprovider -q \
  packages/uad_transport/test_secure_transport.py::test_fixture_policy_metadata_matches_contract \
  packages/uad_transport/test_secure_transport.py::test_fixture_cases_name_the_acceptance_matrix
```

## Collector-to-buffer handoff

The observation envelope permits an object-valued `raw_value`. The reference
buffer accepts raw text. Integration evidence should show the representation
passed at that boundary and verify that the original source payload and its
lineage survive queueing and replay. [Observation envelope](../../schemas/observations/v1.json)
· [Buffer contract](../../docs/planning/e03/buffer.md)

## Compiled daemon evidence

The [daemon verification workflow](../../.github/workflows/daemon-spike.yml)
exercises the Go spike against the Python manifest, action, observation and
batch contracts. [ADR 0004](../../docs/adrs/0004-m2-daemon-spike-evaluation.md)
records the native-host qualification, signed binary evidence and maintainer
approvals required for promotion. Record the tested commit, commands, results
and any deferred checks when reporting E03 acceptance.
