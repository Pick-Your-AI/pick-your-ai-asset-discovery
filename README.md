<!-- showcase:banner:start -->
<p align="center">
  <img src="docs/images/banner.png" alt="pick-your-ai-asset-discovery by Pick Your AI" width="100%">
</p>
<!-- showcase:banner:end -->

<!-- showcase:nav:start -->
**Pick Your AI** · [All repositories](https://github.com/Pick-Your-AI) · [Docs](docs/) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
<!-- showcase:nav:end -->

<div align="center">

# Pick Your AI Asset Discovery

<!-- showcase:badges:start -->
![Language Python](https://img.shields.io/badge/language-Python-115E59)
![Type Infrastructure](https://img.shields.io/badge/type-Infrastructure-0F766E)
![License MIT](https://img.shields.io/badge/license-MIT-115E59)
<!-- showcase:badges:end -->

<!-- showcase:tagline:start -->
<!-- showcase:tagline:generated sha256=3c4e83dac4f5b138193d908eb6e0f8f974d52ec9c90e3de4e8aaf74fa0b55fd0 -->
**Collect hardware and software asset inventories passively into three isolated PostgreSQL schemas for Pick Your AI.**
<!-- showcase:tagline:end -->

</div>

---

## About

`pick-your-ai-asset-discovery` (formerly `universal-asset-discovery`) is the canonical monorepository for Pick Your AI's passive hardware and software asset discovery platform, coordinated under [Organization Project #17](https://github.com/orgs/Pick-Your-AI/projects/17). It gathers read-only inventory observations from local and enrolled sources (`boinc`, `foldingathome`, `fleet`, `osquery`, and scoped native/platform adapters), preserves immutable source provenance and raw observations in PostgreSQL 16, and matches normalized records against shared hardware and software catalogs.

Core architectural invariants enforced across the codebase and contracts:

- **Three isolated PostgreSQL 16 schemas** ([ADR-0001](docs/adrs/0001-separate-collections.md), [three-collections.md](docs/architecture/three-collections.md)): `user_data` (protected by row-level security on `uad.tenant_id`), `hardware_catalog` (tenant-free), and `software_catalog` (tenant-free), with schema-scoped database roles and zero cross-schema foreign keys.
- **Strictly passive read-only discovery** ([ADR-0002](docs/adrs/0002-passive-source-contract.md)): collectors read status and inventory only; active compute participation remains disabled (`compute_opt_in: false`).
- **Explicit unknowns:** missing or unresolved observations remain `unknown` / `unresolved` rather than coercing to `false` or compatible.
- **Dual-plane reads and async-only raw exports:** private tenant routes stay separated from tenant-free catalog routes, synchronous `include_raw=true` fails closed (`403`), and the SSR Dashboard BFF (`apps/dashboard_bff/server.py`) uses `HttpOnly; SameSite=Strict` sessions so `tenant_id` never appears in browser URLs or HTML attributes.

> [!NOTE]
> **Alpha / synthetic status:** Scoped to a loopback-only local alpha lab with synthetic fixtures (`0.1.0-alpha.0+synthetic`, `operational_approval_granted: false`, `compute_opt_in: false`; see [llms.txt](llms.txt) and [docs/release/alpha.md](docs/release/alpha.md)). All 8 source rows in [project/source-matrix.yaml](project/source-matrix.yaml) and all 22 platform rows in [project/platform-matrix.yaml](project/platform-matrix.yaml) remain `not-yet-verified` pending live-host verification and human sign-off on [ADR-0003](docs/adrs/0003-open-decisions.md) (`1A`–`6A`).

## Install

Core libraries, runtime services, and validators target Python 3.12+ with zero third-party runtime dependencies (`packages/uad_runtime/pyproject.toml`). Optional components require:

- **PostgreSQL 16 verification and live runtime:** `psycopg[binary]` and Docker Compose (`postgres:16.8-alpine`).
- **Offline test suite:** `pytest>=8`.
- **M2+ passive collector daemon spike (`daemon/`):** Go 1.22 (`daemon/go.mod`, standard library only).

```bash
git clone https://github.com/Pick-Your-AI/pick-your-ai-asset-discovery.git
cd pick-your-ai-asset-discovery
python3 -m pip install "pytest>=8" "psycopg[binary]"
```

## Quick Start

Run the offline artifact validation and unit/contract test suite:

```bash
python3 -B scripts/validation/validate_artifacts.py
PYTHONPATH=packages pytest -q
```

Boot the disposable loopback PostgreSQL 16.8 stack (`127.0.0.1:54329`) and verify schema migrations, RLS isolation, and storage contracts:

```bash
docker compose -f dev/compose.yaml up -d
UAD_TEST_PG_DSN="postgresql://uad_dev:uad-dev-throwaway@127.0.0.1:54329/uad_dev" \
  python3 -B database/verify_postgres.py
docker compose -f dev/compose.yaml down -v
```

Run the loopback Alpha Live-Lab Compose stack (`deploy/compose/alpha-live-lab/README.md`) end to end:

```bash
docker compose -f deploy/compose/alpha-live-lab/compose.yaml config -q
docker compose -f deploy/compose/alpha-live-lab/compose.yaml up -d --build --wait
python3 -B deploy/compose/alpha-live-lab/smoke_live_compose.py
docker compose -f deploy/compose/alpha-live-lab/compose.yaml down -v
```

## Usage

### Architecture and Data Flow

Passive collectors (`services/runtime/pg_backend.py` in Python or `daemon/cmd/uad-collector` in Go 1.22) obtain short-lived RS256/ES256 OIDC tokens, post bounded batches (`<= 1 MiB`, `<= 500` records) to `ingest-gateway`, and persist raw envelopes plus ID-only outbox rows in `user_data`. `ingest-worker` leases fair queue slices, normalizes observations, rolls monthly history partitions, and matches catalog entries against `hardware_catalog` and `software_catalog`.

```mermaid
flowchart LR
  subgraph Sources["Loopback / Enrolled Sources (Read-Only)"]
    S1["BOINC GUI RPC<br/>127.0.0.1:31416"]
    S2["Folding@home Bastet<br/>127.0.0.1:7396"]
    S3["Fleet Observer API<br/>HTTPS GET"]
    S4["osquery Logs / Sandbox<br/>Allowlisted SELECT"]
  end

  subgraph Collectors["Passive Collectors"]
    C1["collector-agent (Python)<br/>services/runtime/pg_backend.py"]
    C2["uad-collector (Go 1.22 spike)<br/>daemon/cmd/uad-collector"]
  end

  OIDC["oidc-stub / JWKS<br/>RS256 & ES256<br/>services/runtime/oidc_jwks.py"]

  subgraph Ingest["Ingestion & Async Projection"]
    GW["ingest-gateway<br/>POST /v1/observations:batch<br/>services/runtime/http_server.py"]
    WK["ingest-worker<br/>OutboxQueueRelay + Normalizer<br/>+ Partition Rollover"]
  end

  subgraph PG["PostgreSQL 16 (Three Isolated Schemas)"]
    UD["user_data (RLS: uad.tenant_id)<br/>raw_envelopes, outbox,<br/>observations, history, consents"]
    HC["hardware_catalog<br/>products, revisions, aliases<br/>(tenant-free)"]
    SC["software_catalog<br/>products, releases, packages<br/>(tenant-free)"]
  end

  subgraph Read["Dual-Plane Read & UI"]
    API["api (ApiRuntimeApp)<br/>/api/v1/tenants/* & /catalog/*<br/>+ AsyncRawExportService"]
    BFF["dashboard (DashboardBffApp)<br/>SSR HTML + HttpOnly Session<br/>apps/dashboard_bff/server.py"]
  end

  S1 & S2 & S3 & S4 --> C1 & C2
  OIDC -. "JWT / JWKS" .-> GW & API
  C1 & C2 -- "Bearer JWT + bounded batch" --> GW
  GW -- "PgObservationSink" --> UD
  UD -- "user_data.outbox (ID-only)" --> WK
  WK -- "PgProjectionWriter" --> UD
  WK -. "Catalog matching" .-> HC & SC
  UD & HC & SC --> API
  API --> BFF
```

### Primary Source Collectors

| Source | Phase | Read-only mechanism | Codebase paths | Matrix status |
| --- | --- | --- | --- | --- |
| `boinc` | Phase 1 | Loopback TCP `127.0.0.1:31416` read-only GUI RPC (`get_state`, `get_host_info`, `get_cc_status`, `get_disk_usage`) and `client_state.xml` check | `collectors/boinc/`, `daemon/internal/collectors/boinc.go` | `not-yet-verified` (`tested_synthetic`) |
| `foldingathome` | Phase 1 | Bastet v8.5 loopback WebSocket `ws://127.0.0.1:7396/api/websocket` initial snapshot only (zero `cmd` frames; legacy v7 port `36330` blocked) | `collectors/foldingathome/`, `daemon/internal/collectors/fah.go` | `not-yet-verified` (`tested_synthetic`) |
| `fleet` | Phase 2 | `GET`-only Observer / Observer+ REST API (`/api/v1/fleet/version`, `/hosts`, `/software/versions`); no redirects or live scripts | `collectors/fleet/`, `daemon/internal/collectors/fleet.go` | `not-yet-verified` (`tested_synthetic`) |
| `osquery` | Phase 2 | Recorded `osqueryd` result logs or isolated `osqueryi --json` single `SELECT` on allowlisted tables (`LIMIT <= 1000`) | `collectors/osquery/`, `daemon/internal/collectors/osquery.go` | `not-yet-verified` (`tested_synthetic`) |
| Native & extended | Phase 1+ | Scoped OS and platform adapters (`linux`, `macos`, `windows`, `android`, `apple`, `arm`, `bsd`, `chromeos`, `cloud`, `containers`, `network`, `virtualization`, etc.) | `collectors/` | `not-yet-verified` (`tested_synthetic`) |

### Plugin Verification and Reproducible Builds

- **Passive plugin manifest contract (`packages/uad_runtime/`):** enforces `adapter_kind == "passive_discovery"`, `target_collections == ["user_data"]`, and signature metadata (`ed25519` / `ecdsa-p256`, `key_id`, 64-hex `digest_sha256`). See [docs/planning/e03/plugins.md](docs/planning/e03/plugins.md).
- **Go 1.22 daemon spike & SPDX 2.3 SBOM (`daemon/`):** mirrors manifest, action-guard, envelope, and batch contracts in pure Go stdlib with reproducible builds (`CGO_ENABLED=0 -trimpath -buildvcs=false`) verified across `linux/amd64`, `darwin/arm64`, and `windows/amd64` ([ADR-0004](docs/adrs/0004-m2-daemon-spike-evaluation.md)).
- **Signed agent updates & offline artifact identity:** `packages/uad_agent_updates/agent_updates.py` validates HMAC-SHA256 canonical update manifests with staged commit/recovery; `scripts/build-release/check_artifact_identity.py` checks SHA-256 digests prior to unpack.

### Repository Layout

| Path | Contents |
| --- | --- |
| `apps/` | Dashboard view-model builders (`apps/dashboard/`) and stdlib SSR Dashboard BFF (`apps/dashboard_bff/server.py`) styled with vendored Pick Your AI brand-kit tokens and self-hosted fonts |
| `collectors/` | 23 source-adapter directories spanning compute clients, endpoint managers, native OS adapters, extended platforms, capability checks, privacy filters, and test helpers |
| `daemon/` | Go 1.22 M2+ passive endpoint collector spike (`cmd/uad-collector/`, `internal/{runtime,collectors}/`, `scripts/repro_build_and_sbom.py`) |
| `database/` & `migrations/` | PostgreSQL 16 three-schema DDL, RLS policies, consolidated migrations (`0000`–`0012`), live verifiers (`verify_postgres.py`, `verify_storage.py`), and versioned schema-change journal gate |
| `deploy/` & `dev/` | OCI Containerfiles, PostgreSQL role bootstrap, rollout manifests, loopback Alpha Live-Lab Compose stack (`deploy/compose/alpha-live-lab/`), and disposable PG 16.8 stack (`dev/compose.yaml`) |
| `docs/` | Architecture, ADRs (`0001`–`0004`), data model, security & threat model, source/platform matrices, release checklists (`alpha.md`, `beta.md`, `roadmap.md`, `production-readiness.md`), runbooks, and quickstart |
| `packages/` | 41 Python 3.12+ libraries for passive plugin runtime, loopback transport/emulators, identity, provenance, normalization, deduplication, catalog matching, and signed agent updates |
| `schemas/` | Canonical JSON contracts for observation envelopes (`v1.json`, `envelope.schema.json`), hardware/software catalogs, `user_data`, and quality checks |
| `services/` | Dual-plane OpenAPI v1 spec (`services/api/`), ingestion gateway/auth/workers (`services/ingest/`), PostgreSQL repositories (`services/pg/`), and runnable HTTP/OIDC/queue-relay/raw-export runtime (`services/runtime/`) |
| `config/`, `infrastructure/`, `ops/` | Environment schemas/overlays, startup validation, observability contracts (alerts, metrics, trace policy, log schema), health probes, backup, and staged rollback specs |
| `project/`, `prompts/`, `scripts/`, `tests/` | Project #17 manifests (`project/manifest.yaml`), per-work-item prompts, artifact/release/GitHub-Project scripts (`scripts/github/README.md`), and offline contract/integration/unit test suites |

## Development

Exact verification commands executed by `.github/workflows/`:

| Workflow | Commands |
| --- | --- |
| `validate.yml` | `python3 -B scripts/validation/validate_artifacts.py`, `PYTHONPATH=packages pytest -q`, and `python3 -B database/verify_postgres.py` against `postgres:16.8-alpine` |
| `postgres-verify.yml` | `python3 -B database/verify_postgres.py`, `python3 -B database/architecture/storage/verify_storage.py`, and `PYTHONPATH=packages pytest -q database/` |
| `daemon-spike.yml` | `cd daemon && go test -v ./...`, `python3 -B daemon/scripts/repro_build_and_sbom.py --build --out-dir /tmp/uad-daemon-dist`, conformance tests, and 3-OS native `benchmark --count 500` |
| `alpha-live-lab.yml` | `docker compose -f deploy/compose/alpha-live-lab/compose.yaml config -q`, build & `up -d --build --wait`, `smoke_live_compose.py`, and `down -v` |
| `verify-planning.yml` | `python3 -B scripts/github/bootstrap_project.py --mode dry-run` and `python3 -B scripts/validation/validate_artifacts.py` |
| `brand-check.yml` | Reusable `Pick-Your-AI/pick-your-ai-brand-kit` `brand-check` workflow (`@v1`, `warn` mode) |

Offline suite runner:

```bash
python3 -B scripts/test-all --suite all
```

### Documentation Map

- **Engineering & delivery:** [Organization Project #17](https://github.com/orgs/Pick-Your-AI/projects/17), [Delivery Roadmap](docs/release/roadmap.md), [Alpha Checklist](docs/release/alpha.md), [Implementation Map](docs/architecture/implementation-map.md), [Agent Execution Guide](docs/agent-prompts/README.md), [GitHub Project Provisioning](scripts/github/README.md)
- **Architecture & decisions:** [Three Collections](docs/architecture/three-collections.md), [Data Flow](docs/architecture/data-flow.md), [ADR-0001](docs/adrs/0001-separate-collections.md), [ADR-0002](docs/adrs/0002-passive-source-contract.md), [ADR-0003](docs/adrs/0003-open-decisions.md), [ADR-0004](docs/adrs/0004-m2-daemon-spike-evaluation.md)
- **Sources, platforms, security & agent guides:** [Source Matrix](docs/sources/integration-matrix.md), [Platform Support](docs/platforms/support.md), [Threat Model](docs/security/threat-model.md), [Quickstart](docs/product/quickstart.md), [llms.txt](llms.txt), [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md)

## Notes

### Governance and Contribution Rules

Follow [CONTRIBUTING.md](CONTRIBUTING.md) (single-writer scoped branches tied to Project #17 issues, three-collection isolation, passive-only discovery, explicit unknowns, and synthetic-only fixtures) and [SECURITY.md](SECURITY.md) (report vulnerabilities privately; never post real device inventories or credentials in issues or PRs). Contributor and automation rules live in [AGENTS.md](AGENTS.md).

## License

MIT License. See [LICENSE](LICENSE).
