"""Live PostgreSQL 16 test for the E14-14 transactional retention deletion worker (#1065).

Applies database/migrations/consolidated/0000..0012, retention_decision.sql,
and retention_worker.sql to a scratch database, seeds synthetic tenants,
devices, policies, consents, legal holds, raw_envelopes, and observations, and
verifies atomic deletion + tombstone + audit_count execution via
user_data.retention_sweep() and RetentionWorker.

Skips when UAD_TEST_PG_DSN and UAD_TEST_PG_CONTAINER are unset; never reported
as passed without a database.
Contract: docs/architecture/contracts/e14-14-retention-policy.md (#1065).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import os
from pathlib import Path
import secrets
import sys
from urllib.parse import urlsplit, urlunsplit
import uuid

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CONSOLIDATED_DIR = ROOT / "database" / "migrations" / "consolidated"
DECISION_SQL = (HERE / "retention_decision.sql").read_text(encoding="utf-8")
WORKER_SQL = (HERE / "retention_worker.sql").read_text(encoding="utf-8")
WORKER_ROLLBACK_SQL = (HERE / "retention_worker_rollback.sql").read_text(encoding="utf-8")


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rp = _load("retention_policy_worker_sql", ROOT / "database" / "retention" / "retention_policy.py")
rw = _load("retention_worker_sql_mod", HERE / "retention_worker.py")

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
DAY = timedelta(days=1)

TENANT_A = "00000000-0000-4000-8000-1065100000aa"
TENANT_B = "00000000-0000-4000-8000-1065100000bb"
TENANT_NO_POLICY = "00000000-0000-4000-8000-1065100000cc"
DEVICE_A1 = "00000000-0000-4000-8000-106510000a01"
DEVICE_A2 = "00000000-0000-4000-8000-106510000a02"
DEVICE_B1 = "00000000-0000-4000-8000-106510000b01"
SOURCE_ID = "00000000-0000-4000-8000-106510000f01"

ENV_EXPIRED = "00000000-0000-4000-9000-106510000101"
OBS_EXPIRED = "00000000-0000-4000-9000-106510000201"
ENV_HELD = "00000000-0000-4000-9000-106510000102"
OBS_HELD = "00000000-0000-4000-9000-106510000202"
ENV_CONSENT = "00000000-0000-4000-9000-106510000103"
OBS_CONSENT = "00000000-0000-4000-9000-106510000203"
ENV_DEFERRED = "00000000-0000-4000-9000-106510000105"
OBS_DEFERRED = "00000000-0000-4000-9000-106510000205"
ENV_B = "00000000-0000-4000-9000-106510000104"
OBS_B = "00000000-0000-4000-9000-106510000204"
HOLD_A1 = "00000000-0000-4000-8000-106510000d01"
HOLD_OBS_DEFERRED = "00000000-0000-4000-8000-106510000d02"
CONSENT_A2 = "00000000-0000-4000-8000-106510000e01"

SHA_EXPIRED = hashlib.sha256(b"expired").hexdigest()
SHA_HELD = hashlib.sha256(b"held").hexdigest()
SHA_CONSENT = hashlib.sha256(b"consent").hexdigest()
SHA_DEFERRED = hashlib.sha256(b"deferred").hexdigest()
SHA_B = hashlib.sha256(b"tenant-b").hexdigest()


def _ts(dt: datetime) -> str:
    return f"'{dt.isoformat()}'::timestamptz"


def _dsn_for_db(dsn: str, database: str) -> str:
    if dsn.startswith(("postgres://", "postgresql://")):
        parts = urlsplit(dsn)
        return urlunsplit((parts.scheme, parts.netloc, "/" + database, parts.query, parts.fragment))
    return f"{dsn} dbname={database}"


SEED = f"""
INSERT INTO user_data.tenants (tenant_id) VALUES ('{TENANT_A}'), ('{TENANT_B}'), ('{TENANT_NO_POLICY}');
INSERT INTO user_data.devices (device_id, tenant_id) VALUES
('{DEVICE_A1}', '{TENANT_A}'), ('{DEVICE_A2}', '{TENANT_A}'), ('{DEVICE_B1}', '{TENANT_B}');

INSERT INTO user_data.retention_policies (tenant_id, record_class, ttl, consent_grace) VALUES
('{TENANT_A}', 'raw_data', interval '30 days', interval '5 days'),
('{TENANT_A}', 'projected_history', interval '30 days', interval '5 days'),
('{TENANT_A}', 'audit_logs', interval '365 days', interval '5 days'),
('{TENANT_A}', 'platform_backups', interval '35 days', interval '5 days'),
('{TENANT_B}', 'raw_data', interval '180 days', interval '5 days'),
('{TENANT_B}', 'projected_history', interval '180 days', interval '5 days'),
('{TENANT_B}', 'audit_logs', interval '365 days', interval '5 days'),
('{TENANT_B}', 'platform_backups', interval '180 days', interval '5 days');

INSERT INTO user_data.raw_envelopes (
    envelope_id, tenant_id, device_id, source_id, source_record_id,
    observed_at, ingested_at, collector_version, schema_version, raw_value, payload_sha256
) VALUES
('{ENV_EXPIRED}', '{TENANT_A}', '{DEVICE_A1}', '{SOURCE_ID}', 'rec-expired', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":1}}', '{SHA_EXPIRED}'),
('{ENV_HELD}', '{TENANT_A}', '{DEVICE_A1}', '{SOURCE_ID}', 'rec-held', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":2}}', '{SHA_HELD}'),
('{ENV_CONSENT}', '{TENANT_A}', '{DEVICE_A2}', '{SOURCE_ID}', 'rec-consent', {_ts(T0 + 25 * DAY)}, {_ts(T0 + 25 * DAY)}, '1.0.0', '1.0.0', '{{"k":3}}', '{SHA_CONSENT}'),
('{ENV_DEFERRED}', '{TENANT_A}', '{DEVICE_A1}', '{SOURCE_ID}', 'rec-deferred', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":5}}', '{SHA_DEFERRED}'),
('{ENV_B}', '{TENANT_B}', '{DEVICE_B1}', '{SOURCE_ID}', 'rec-b', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":4}}', '{SHA_B}');

INSERT INTO user_data.observations (
    observation_id, tenant_id, device_id, envelope_id, source_id, source_record_id,
    observed_at, ingested_at, collector_version, schema_version, normalized_value
) VALUES
('{OBS_EXPIRED}', '{TENANT_A}', '{DEVICE_A1}', '{ENV_EXPIRED}', '{SOURCE_ID}', 'rec-expired', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":1}}'),
('{OBS_HELD}', '{TENANT_A}', '{DEVICE_A1}', '{ENV_HELD}', '{SOURCE_ID}', 'rec-held', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":2}}'),
('{OBS_CONSENT}', '{TENANT_A}', '{DEVICE_A2}', '{ENV_CONSENT}', '{SOURCE_ID}', 'rec-consent', {_ts(T0 + 25 * DAY)}, {_ts(T0 + 25 * DAY)}, '1.0.0', '1.0.0', '{{"k":3}}'),
('{OBS_DEFERRED}', '{TENANT_A}', '{DEVICE_A1}', '{ENV_DEFERRED}', '{SOURCE_ID}', 'rec-deferred', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":5}}'),
('{OBS_B}', '{TENANT_B}', '{DEVICE_B1}', '{ENV_B}', '{SOURCE_ID}', 'rec-b', {_ts(T0)}, {_ts(T0)}, '1.0.0', '1.0.0', '{{"k":4}}');

-- Record-level holds:
--   HOLD_A1 protects ENV_HELD directly while OBS_HELD expires by TTL.
--   HOLD_OBS_DEFERRED protects OBS_DEFERRED so ENV_DEFERRED stays deferred by FK (counted retained).
INSERT INTO user_data.legal_holds (hold_id, tenant_id, scope, target_id, reason, placed_at, released_at) VALUES
('{HOLD_A1}', '{TENANT_A}', 'record', '{ENV_HELD}', 'synthetic hold', {_ts(T0 + 5 * DAY)}, NULL),
('{HOLD_OBS_DEFERRED}', '{TENANT_A}', 'record', '{OBS_DEFERRED}', 'synthetic child hold', {_ts(T0 + 5 * DAY)}, NULL);

-- Consent on DEVICE_A2 revoked at day 26 (grace 5 -> expires at day 31, before TTL at day 55).
INSERT INTO user_data.consents (consent_id, tenant_id, device_id, purpose, granted_at, revoked_at) VALUES
('{CONSENT_A2}', '{TENANT_A}', '{DEVICE_A2}', 'passive_discovery', {_ts(T0)}, {_ts(T0 + 26 * DAY)});
"""


@pytest.mark.skipif(
    not (os.environ.get("UAD_TEST_PG_DSN") or os.environ.get("UAD_TEST_PG_CONTAINER")),
    reason="live PostgreSQL 16 not configured: set UAD_TEST_PG_DSN or UAD_TEST_PG_CONTAINER",
)
def test_retention_worker_deletes_and_records_atomically_on_postgres_16() -> None:
    v = _load("verify_consolidated_worker_1065", CONSOLIDATED_DIR / "verify_consolidated.py")
    dsn = os.environ.get("UAD_TEST_PG_DSN")
    root = v.PsqlRunner(
        container=os.environ.get("UAD_TEST_PG_CONTAINER"),
        dsn=dsn,
        user=os.environ.get("UAD_TEST_PG_USER", "postgres"),
    )
    scratch = "uad_retention_worker_" + secrets.token_hex(4)
    root.run(f"CREATE DATABASE {scratch};")
    try:
        db = root.on(scratch)
        for name in v.EXPECTED_FILES:
            db.run((CONSOLIDATED_DIR / name).read_text(encoding="utf-8"), single_transaction=True)
        db.run(DECISION_SQL, single_transaction=True)
        db.run(WORKER_SQL, single_transaction=True)
        db.run(SEED, single_transaction=True)

        worker = rw.RetentionWorker()
        sweep_at = T0 + 31 * DAY

        # 1. Dry run returns expected counts (including FK-deferred raw_data) and changes zero rows.
        dry = worker.sweep_via_psql(db, TENANT_A, sweep_at, dry_run=True)
        expected_counts = {
            ("projected_history", "expired_consent"): 1,
            ("projected_history", "expired_ttl"): 2,
            ("projected_history", "held"): 1,
            ("raw_data", "expired_consent"): 1,
            ("raw_data", "expired_ttl"): 1,
            ("raw_data", "held"): 1,
            ("raw_data", "retained"): 1,
        }
        assert dry.count_map() == expected_counts
        assert db.run("SELECT count(*) FROM user_data.observations;") == "5"
        assert db.run("SELECT count(*) FROM user_data.raw_envelopes;") == "5"
        assert db.run("SELECT count(*) FROM user_data.retention_tombstones;") == "0"
        assert db.run("SELECT count(*) FROM user_data.retention_audit_counts;") == "0"

        # 2. Commit deletes expired rows, preserves held & FK-deferred rows, and
        #    writes UUIDv5 tombstones + audit counts atomically.
        run_id = "00000000-0000-4000-8000-106599990001"
        committed = worker.sweep_via_psql(db, TENANT_A, sweep_at, run_id=run_id, dry_run=False)
        assert committed.count_map() == expected_counts

        assert db.run("SELECT observation_id::text FROM user_data.observations ORDER BY 1;") == f"{OBS_B}\n{OBS_DEFERRED}"
        assert db.run("SELECT envelope_id::text FROM user_data.raw_envelopes ORDER BY 1;") == f"{ENV_HELD}\n{ENV_B}\n{ENV_DEFERRED}"

        tomb_rows = db.run(
            f"SET LOCAL ROLE uad_retention_worker;\n"
            f"SELECT set_config('uad.tenant_id', '{TENANT_A}', true);\n"
            f"SELECT tombstone_id::text || '|' || record_class || '|' || record_id::text || '|' || reason "
            f"FROM user_data.retention_tombstones ORDER BY record_class, record_id;",
            single_transaction=True,
        ).splitlines()
        got_tombs = {tuple(line.split("|")) for line in tomb_rows if "|" in line}
        expected_tombs = {
            (str(uuid.uuid5(rp.TOMBSTONE_NAMESPACE, f"{TENANT_A}:{OBS_EXPIRED}")), "projected_history", OBS_EXPIRED, "expired_ttl"),
            (str(uuid.uuid5(rp.TOMBSTONE_NAMESPACE, f"{TENANT_A}:{OBS_HELD}")), "projected_history", OBS_HELD, "expired_ttl"),
            (str(uuid.uuid5(rp.TOMBSTONE_NAMESPACE, f"{TENANT_A}:{OBS_CONSENT}")), "projected_history", OBS_CONSENT, "expired_consent"),
            (str(uuid.uuid5(rp.TOMBSTONE_NAMESPACE, f"{TENANT_A}:{ENV_EXPIRED}")), "raw_data", ENV_EXPIRED, "expired_ttl"),
            (str(uuid.uuid5(rp.TOMBSTONE_NAMESPACE, f"{TENANT_A}:{ENV_CONSENT}")), "raw_data", ENV_CONSENT, "expired_consent"),
        }
        assert got_tombs == expected_tombs

        audit_rows = db.run(
            f"SET LOCAL ROLE uad_retention_worker;\n"
            f"SELECT set_config('uad.tenant_id', '{TENANT_A}', true);\n"
            f"SELECT record_class || '|' || action || '|' || record_count "
            f"FROM user_data.retention_audit_counts WHERE run_id = '{run_id}'::uuid ORDER BY 1;",
            single_transaction=True,
        ).splitlines()
        got_audits = {
            (cls, act): int(cnt)
            for line in audit_rows
            if "|" in line
            for cls, act, cnt in [line.split("|")]
        }
        assert got_audits == expected_counts

        # 3. psycopg v3 sweep_db() live check when UAD_TEST_PG_DSN is set.
        if dsn:
            import psycopg

            with psycopg.connect(_dsn_for_db(dsn, scratch), autocommit=True) as conn:
                db_dry = worker.sweep_db(conn, TENANT_A, sweep_at + DAY, dry_run=True)
                assert not conn.closed
                assert db_dry.count_map() == {
                    ("projected_history", "held"): 1,
                    ("raw_data", "held"): 1,
                    ("raw_data", "retained"): 1,
                }
                # Release child hold so ENV_DEFERRED + OBS_DEFERRED expire on next commit sweep.
                run_id_2 = "00000000-0000-4000-8000-106599990002"
                db.run(
                    f"UPDATE user_data.legal_holds SET released_at = {_ts(sweep_at + DAY)} "
                    f"WHERE hold_id = '{HOLD_OBS_DEFERRED}'::uuid;",
                    single_transaction=True,
                )
                db_commit = worker.sweep_db(conn, TENANT_A, sweep_at + DAY, run_id=run_id_2, dry_run=False)
                assert not conn.closed
                assert db_commit.count_map() == {
                    ("projected_history", "expired_ttl"): 1,
                    ("raw_data", "expired_ttl"): 1,
                    ("raw_data", "held"): 1,
                }
                assert db.run("SELECT observation_id::text FROM user_data.observations;") == OBS_B

        # 4. Fail-closed: tenant without policy raises and leaves TENANT_B intact.
        with pytest.raises(v.SqlError, match="no complete retention policy"):
            worker.sweep_via_psql(db, TENANT_NO_POLICY, sweep_at, dry_run=False)
        assert db.run("SELECT count(*) FROM user_data.observations;") == "1"

        # 5. Least privilege inside a single transaction: uad_retention_worker cannot
        #    read payload columns or DELETE tombstones.
        with pytest.raises(v.SqlError):
            db.run(
                "SET LOCAL ROLE uad_retention_worker; SELECT raw_value FROM user_data.raw_envelopes;",
                single_transaction=True,
            )
        with pytest.raises(v.SqlError):
            db.run(
                "SET LOCAL ROLE uad_retention_worker; DELETE FROM user_data.retention_tombstones;",
                single_transaction=True,
            )
        assert db.run(
            "SELECT has_function_privilege('uad_tenant_reader', "
            "'user_data.retention_sweep(uuid,timestamptz,uuid,boolean)', 'EXECUTE');"
        ) == "f"

        # 6. Rollback cleanly removes functions and revokes worker privileges.
        db.run(WORKER_ROLLBACK_SQL, single_transaction=True)
        assert db.run("SELECT count(*) FROM pg_proc WHERE proname IN ('retention_sweep', 'retention_tombstone_id');") == "0"
        db.run(WORKER_SQL, single_transaction=True)
        assert db.run("SELECT count(*) FROM pg_proc WHERE proname IN ('retention_sweep', 'retention_tombstone_id');") == "2"
    finally:
        root.run(f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE);")
