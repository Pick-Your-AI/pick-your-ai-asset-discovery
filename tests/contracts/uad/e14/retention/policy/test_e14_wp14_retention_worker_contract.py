"""Offline contract checks for the E14-14 transactional retention deletion worker (#1065).

Checks database/retention/policy/retention_worker.sql, retention_worker_rollback.sql,
and retention_worker.py against docs/architecture/contracts/e14-14-retention-policy.md
without requiring a live PostgreSQL server.
"""
from __future__ import annotations

from datetime import datetime, timezone, tzinfo
import importlib.util
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[6]
POLICY_DIR = ROOT / "database" / "retention" / "policy"
FORWARD = (POLICY_DIR / "retention_worker.sql").read_text(encoding="utf-8")
ROLLBACK = (POLICY_DIR / "retention_worker_rollback.sql").read_text(encoding="utf-8")
CONTRACT = (ROOT / "docs" / "architecture" / "contracts" / "e14-14-retention-policy.md").read_text(encoding="utf-8")


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rp = _load("retention_policy_worker_contract", ROOT / "database" / "retention" / "retention_policy.py")
rw = _load("retention_worker_contract_mod", POLICY_DIR / "retention_worker.py")


def _code(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql).upper()


def test_worker_sql_is_invoker_with_pinned_search_path_and_calls_retention_decide() -> None:
    code = _code(FORWARD)
    assert "CREATE FUNCTION USER_DATA.RETENTION_SWEEP(" in code
    assert "CREATE FUNCTION USER_DATA.RETENTION_TOMBSTONE_ID(" in code
    assert "SECURITY INVOKER" in code and "SECURITY DEFINER" not in code
    assert "SET SEARCH_PATH = PG_CATALOG, PG_TEMP" in code
    assert "USER_DATA.RETENTION_DECIDE(" in code
    assert "IF V_POLICY_COUNT <> 4 THEN" in code
    assert "PG_ADVISORY_XACT_LOCK(" in code
    assert "IF FOUND THEN" in code
    assert "CREATE TEMP TABLE" not in code
    assert "TRUNCATE" not in code


def test_worker_grants_exclude_payload_columns_and_append_only_mutations() -> None:
    code = _code(FORWARD)
    assert "SET LOCAL ROLE UAD_MIGRATOR;" in code and "RESET ROLE;" in code
    assert "RAW_VALUE" not in code
    assert "NORMALIZED_VALUE" not in code
    assert "GRANT SELECT (ENVELOPE_ID, TENANT_ID, DEVICE_ID, SOURCE_ID, SOURCE_RECORD_ID, INGESTED_AT, PAYLOAD_SHA256)," in code
    assert "DELETE ON USER_DATA.RAW_ENVELOPES TO UAD_RETENTION_WORKER;" in code
    assert "GRANT SELECT (OBSERVATION_ID, TENANT_ID, DEVICE_ID, ENVELOPE_ID, SOURCE_ID, SOURCE_RECORD_ID, INGESTED_AT)," in code
    assert "DELETE ON USER_DATA.OBSERVATIONS TO UAD_RETENTION_WORKER;" in code
    assert "REVOKE ALL ON FUNCTION USER_DATA.RETENTION_SWEEP(UUID, TIMESTAMPTZ, UUID, BOOLEAN) FROM PUBLIC;" in code
    assert "REVOKE ALL ON FUNCTION USER_DATA.RETENTION_TOMBSTONE_ID(UUID, UUID) FROM PUBLIC;" in code
    assert "GRANT EXECUTE ON FUNCTION USER_DATA.RETENTION_SWEEP(UUID, TIMESTAMPTZ, UUID, BOOLEAN)" in code
    assert "UPDATE " not in code


def test_worker_deletes_projections_before_envelopes_and_writes_tombstones_and_counts() -> None:
    code = _code(FORWARD)
    del_obs = code.index("DELETE FROM USER_DATA.OBSERVATIONS")
    del_env = code.index("DELETE FROM USER_DATA.RAW_ENVELOPES")
    tomb = code.index("INSERT INTO USER_DATA.RETENTION_TOMBSTONES")
    counts = code.index("INSERT INTO USER_DATA.RETENTION_AUDIT_COUNTS")
    assert del_obs < del_env < counts
    assert del_obs < tomb < counts
    assert "USER_DATA.RETENTION_TOMBSTONE_ID(" in code


def test_worker_rollback_drops_functions_and_revokes_grants() -> None:
    code = _code(ROLLBACK)
    assert "DROP FUNCTION IF EXISTS USER_DATA.RETENTION_SWEEP(UUID, TIMESTAMPTZ, UUID, BOOLEAN);" in code
    assert "DROP FUNCTION IF EXISTS USER_DATA.RETENTION_TOMBSTONE_ID(UUID, UUID);" in code
    assert "REVOKE SELECT, DELETE ON USER_DATA.RAW_ENVELOPES, USER_DATA.OBSERVATIONS FROM UAD_RETENTION_WORKER;" in code


def test_python_worker_fails_closed_on_bad_inputs_and_builds_valid_sql() -> None:
    at = datetime(2026, 2, 1, tzinfo=timezone.utc)
    tid = "00000000-0000-4000-8000-1065100000aa"
    rid = "00000000-0000-4000-8000-106599990001"

    class _NoneOffsetTz(tzinfo):
        def utcoffset(self, dt):
            return None

        def dst(self, dt):
            return None

        def tzname(self, dt):
            return None

    with pytest.raises(rw.RetentionWorkerError):
        rw.build_sweep_sql("not-a-uuid", at)
    with pytest.raises(rw.RetentionWorkerError):
        rw.build_sweep_sql(tid, datetime(2026, 2, 1))
    with pytest.raises(rw.RetentionWorkerError):
        rw.build_sweep_sql(tid, datetime(2026, 2, 1, tzinfo=_NoneOffsetTz()))
    with pytest.raises(rw.RetentionWorkerError):
        rw.build_sweep_sql(tid, at, dry_run="yes")  # type: ignore[arg-type]

    for bad_line in ("projected_history|expired_ttl|-5", "projected_history|expired_ttl|abc", "bad|row"):
        with pytest.raises(rw.RetentionWorkerError):
            rw.parse_sweep_lines([bad_line], run_id=rid, tenant_id=tid, at=at, dry_run=True)

    got_rid, dry_sql = rw.build_sweep_sql(tid, at, run_id=rid, dry_run=True)
    assert got_rid == rid
    assert "SET LOCAL ROLE uad_retention_worker;" in dry_sql
    assert "set_config('uad.tenant_id'" in dry_sql
    assert "user_data.retention_sweep(" in dry_sql
    assert "true" in dry_sql

    class FakeDb:
        def __init__(self, result: object = "projected_history|expired_ttl|2\nraw_data|held|1\n") -> None:
            self.calls: list[tuple[str, bool]] = []
            self.result = result

        def run(self, sql: str, *, single_transaction: bool = False):
            self.calls.append((sql, single_transaction))
            return self.result

    db = FakeDb()
    outcome = rw.RetentionWorker().sweep_via_psql(db, tid, at, run_id=rid, dry_run=False)
    assert db.calls[0][1] is True
    assert "false" in db.calls[0][0]
    assert outcome.count_map() == {("projected_history", "expired_ttl"): 2, ("raw_data", "held"): 1}

    with pytest.raises(rw.RetentionWorkerError, match="unexpected db.run output type"):
        rw.RetentionWorker().sweep_via_psql(FakeDb(None), tid, at)


def test_python_worker_sweep_db_uses_transaction_without_closing_psycopg_conn() -> None:
    at = datetime(2026, 2, 1, tzinfo=timezone.utc)
    tid = "00000000-0000-4000-8000-1065100000aa"
    rid = "00000000-0000-4000-8000-106599990001"

    class FakeCursor:
        def __init__(self, statements: list[tuple[str, object]]) -> None:
            self.statements = statements

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql: str, params=None) -> None:
            self.statements.append((sql.strip(), params))

        def fetchall(self):
            return [("projected_history", "expired_ttl", 3), ("raw_data", "retained", 1)]

    class FakeTx:
        def __init__(self, events: list[str]) -> None:
            self.events = events

        def __enter__(self):
            self.events.append("tx_enter")
            return self

        def __exit__(self, exc_type, *_args):
            self.events.append("tx_exit")
            return False

    class FakePsycopgConn:
        def __init__(self) -> None:
            self.events: list[str] = []
            self.statements: list[tuple[str, object]] = []
            self.closed = False

        def __enter__(self):
            raise AssertionError("sweep_db must not enter psycopg conn context (which closes conn)")

        def __exit__(self, *_args):
            self.closed = True
            return False

        def transaction(self):
            return FakeTx(self.events)

        def cursor(self):
            return FakeCursor(self.statements)

    conn = FakePsycopgConn()
    outcome = rw.RetentionWorker().sweep_db(conn, tid, at, run_id=rid, dry_run=False)
    assert not conn.closed
    assert conn.events == ["tx_enter", "tx_exit"]
    assert conn.statements[0][0] == "SET LOCAL ROLE uad_retention_worker;"
    assert conn.statements[1][0] == "SELECT set_config('uad.tenant_id', %s, true);"
    assert "user_data.retention_sweep(" in conn.statements[2][0]
    assert conn.statements[3][0] == "RESET ROLE;"
    assert outcome.count_map() == {("projected_history", "expired_ttl"): 3, ("raw_data", "retained"): 1}


def test_contract_and_live_worker_test_present() -> None:
    assert "retention_worker.sql" in CONTRACT
    assert "user_data.retention_sweep" in CONTRACT
    assert "test_retention_worker_deletes_and_records_atomically_on_postgres_16" in CONTRACT
    live = (POLICY_DIR / "test_retention_worker_sql.py").read_text(encoding="utf-8")
    assert "def test_retention_worker_deletes_and_records_atomically_on_postgres_16" in live
    assert "UAD_TEST_PG_DSN" in live and "UAD_TEST_PG_CONTAINER" in live
    assert str(rp.TOMBSTONE_NAMESPACE).replace("-", "") in FORWARD
