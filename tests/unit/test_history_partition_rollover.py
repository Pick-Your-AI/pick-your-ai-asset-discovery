"""Unit tests for the observation history partition rollover in services/runtime/pg_backend.py.

Migration 0008 creates observation_history_monthly partitions only for the
migration month plus two and has no DEFAULT partition, so the ingest worker
must keep calling the bounded rollover function or history inserts fail once
the window runs out.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.runtime import pg_backend  # noqa: E402


class _Cursor:
    def __init__(self, conn: "_Conn") -> None:
        self.conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        norm = " ".join(sql.split())
        self.conn.statements.append(norm)
        if self.conn.fail:
            raise RuntimeError("synthetic outage")
        self._rows = (
            [(name,) for name in self.conn.created]
            if "ensure_observation_history_partitions" in norm
            else []
        )

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _Conn:
    def __init__(self, created: list[str], *, fail: bool = False) -> None:
        self.created = created
        self.fail = fail
        self.statements: list[str] = []
        self.in_transaction = False

    def __enter__(self) -> "_Conn":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    @contextmanager
    def transaction(self):
        self.in_transaction = True
        yield
        self.in_transaction = False

    def cursor(self) -> _Cursor:
        assert self.in_transaction
        return _Cursor(self)


def test_rollover_runs_the_bounded_function_as_migrator_with_the_0008_window() -> None:
    conn = _Conn(["observation_history_m2027_03"])
    assert pg_backend.roll_history_partitions(conn) == ["observation_history_m2027_03"]
    assert conn.statements[0] == "SET LOCAL ROLE uad_migrator"
    assert conn.statements[1] == "SET LOCAL lock_timeout = '5s'"
    call = conn.statements[2]
    assert "user_data.ensure_observation_history_partitions(" in call
    assert "date_trunc('month', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'" in call
    assert "date_trunc('month', (now() + interval '2 months') AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'" in call
    # The window matches the seed in migration 0008, which the function itself bounds.
    migration = (ROOT / "database/migrations/consolidated/0008_expand_partitioned_history.sql").read_text()
    assert "date_trunc('month', (now() + interval '2 months') AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'" in migration


def test_rollover_runs_at_most_once_per_interval_and_retries_after_failure() -> None:
    now = [1000.0]
    conns: list[_Conn] = []
    fail = [True]
    logs: list[str] = []

    def connect() -> _Conn:
        conns.append(_Conn(["observation_history_m2027_03"], fail=fail[0]))
        return conns[-1]

    rollover = pg_backend.HistoryPartitionRollover(
        connect, interval_s=3600.0, retry_s=60.0, clock=lambda: now[0], log=logs.append
    )
    assert rollover.run_if_due() is None          # outage: reported, loop keeps going
    assert logs == ["[history-partitions] rollover error: RuntimeError"]
    now[0] += 30.0
    assert rollover.run_if_due() is None and len(conns) == 1   # not yet due for retry
    fail[0] = False
    now[0] += 30.0
    assert rollover.run_if_due() == ["observation_history_m2027_03"]
    assert len(conns) == 2
    now[0] += 3599.0
    assert rollover.run_if_due() is None and len(conns) == 2   # within the interval
    now[0] += 1.0
    assert rollover.run_if_due() == ["observation_history_m2027_03"] and len(conns) == 3


def test_ingest_worker_rollover_requires_explicit_opt_in(monkeypatch: Any, tmp_path: Path) -> None:
    class _StopEvent:
        def __init__(self) -> None:
            self.calls = 0

        def is_set(self) -> bool:
            self.calls += 1
            return self.calls > 1

        def wait(self, _timeout: float) -> None:
            return None

    class _FakeWorker:
        def __init__(self) -> None:
            self.drains = 0

        def drain(self, _tenants: list[str], *, max_messages: int = 50) -> None:
            del max_messages
            self.drains += 1

    class _FakeBackend:
        def __init__(self, _tx_manager: Any) -> None:
            self.worker = _FakeWorker()

        def build_worker(self, *, worker_id: str) -> _FakeWorker:
            del worker_id
            return self.worker

    rollover_instances: list[Any] = []

    class _FakeRollover:
        def __init__(self, _connect: Any) -> None:
            self.calls = 0
            rollover_instances.append(self)

        def run_if_due(self) -> None:
            self.calls += 1

    monkeypatch.setenv("UAD_PG_DSN", "postgresql://worker@localhost/uad")
    monkeypatch.setenv("UAD_WORKER_READY_FILE", str(tmp_path / "ready"))
    monkeypatch.delenv("UAD_HISTORY_PARTITION_ROLLOVER", raising=False)
    monkeypatch.setattr(pg_backend, "_wait_and_bootstrap_db", lambda _dsn: None)
    monkeypatch.setattr(pg_backend, "PgTxManager", lambda dsn: dsn)
    monkeypatch.setattr(pg_backend, "PgBackedRuntimeBackend", _FakeBackend)
    monkeypatch.setattr(pg_backend, "HistoryPartitionRollover", _FakeRollover)
    monkeypatch.setattr(pg_backend.threading, "Event", _StopEvent)
    monkeypatch.setattr(pg_backend.signal, "signal", lambda *_args: None)

    assert pg_backend._serve_worker_cli() == 0
    assert rollover_instances == []

    monkeypatch.setenv("UAD_HISTORY_PARTITION_ROLLOVER", "1")
    assert pg_backend._serve_worker_cli() == 0
    assert len(rollover_instances) == 1
    assert rollover_instances[0].calls == 1


def test_roll_history_partitions_cli_entrypoint(monkeypatch: Any) -> None:
    import types

    conn = _Conn(["observation_history_m2027_03"])
    monkeypatch.setenv("UAD_PG_DSN", "postgresql://migrator@localhost/uad")
    monkeypatch.setitem(sys.modules, "psycopg", types.SimpleNamespace(connect=lambda _dsn: conn))
    assert pg_backend._main_cli(["roll-history-partitions"]) == 0
    assert conn.statements[0] == "SET LOCAL ROLE uad_migrator"
    assert conn.statements[1] == "SET LOCAL lock_timeout = '5s'"
