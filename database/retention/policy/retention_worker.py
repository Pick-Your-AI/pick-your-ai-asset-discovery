"""Transactional PostgreSQL retention deletion worker (UAD-E14-WP14, #1065).

Contract: docs/architecture/contracts/e14-14-retention-policy.md.
Standard library only (Python 3.12+). Executes user_data.retention_sweep()
inside a single transaction as uad_retention_worker under forced RLS
(uad.tenant_id), deleting expired observations and raw_envelopes while writing
payload-free retention_tombstones and retention_audit_counts atomically.
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
import uuid


class RetentionWorkerError(ValueError):
    """Fail-closed validation error for worker inputs."""


def _validate_uuid(value: str, *, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise RetentionWorkerError(f"{field_name} must be a non-empty UUID string")
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise RetentionWorkerError(f"{field_name} is not a valid UUID: {value!r}") from exc


def _validate_utc(ts: datetime) -> datetime:
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.tzinfo.utcoffset(ts) is None:
        raise RetentionWorkerError(f"naive or invalid datetime {ts!r}: use timezone-aware UTC")
    return ts.astimezone(timezone.utc)


@dataclass(frozen=True)
class SweepCount:
    """Per-(record_class, action) count emitted by user_data.retention_sweep."""

    record_class: str
    action: str
    record_count: int


@dataclass(frozen=True)
class SweepOutcome:
    """Structured result of one transactional tenant retention sweep."""

    run_id: str
    tenant_id: str
    at: datetime
    dry_run: bool
    counts: tuple[SweepCount, ...]

    def count_map(self) -> dict[tuple[str, str], int]:
        return {(c.record_class, c.action): c.record_count for c in self.counts}


def build_sweep_sql(
    tenant_id: str,
    at: datetime,
    *,
    run_id: str | None = None,
    dry_run: bool = True,
) -> tuple[str, str]:
    """Return (run_id, single_transaction_sql) for psql/PsqlRunner execution."""
    tid = _validate_uuid(tenant_id, field_name="tenant_id")
    utc_at = _validate_utc(at)
    rid = _validate_uuid(run_id, field_name="run_id") if run_id is not None else str(uuid.uuid4())
    if not isinstance(dry_run, bool):
        raise RetentionWorkerError("dry_run must be a bool")
    dry_sql = "true" if dry_run else "false"
    sql = f"""
SET LOCAL ROLE uad_retention_worker;
SELECT set_config('uad.tenant_id', '{tid}', true);
SELECT record_class || '|' || action || '|' || record_count
  FROM user_data.retention_sweep(
      '{tid}'::uuid,
      '{utc_at.isoformat()}'::timestamptz,
      '{rid}'::uuid,
      {dry_sql}
  );
RESET ROLE;
"""
    return rid, sql


def parse_sweep_lines(
    lines: list[str],
    *,
    run_id: str,
    tenant_id: str,
    at: datetime,
    dry_run: bool,
) -> SweepOutcome:
    """Parse pipe-delimited rows returned by build_sweep_sql()."""
    counts: list[SweepCount] = []
    for raw in lines:
        line = raw.strip()
        if not line or "|" not in line:
            continue
        parts = line.split("|")
        if len(parts) != 3:
            raise RetentionWorkerError(f"unexpected sweep output row: {line!r}")
        record_class, action, count_str = parts
        try:
            count_val = int(count_str)
        except ValueError as exc:
            raise RetentionWorkerError(f"non-integer sweep count in row: {line!r}") from exc
        if count_val < 0:
            raise RetentionWorkerError(f"negative sweep count in row: {line!r}")
        counts.append(SweepCount(record_class, action, count_val))
    return SweepOutcome(
        run_id=run_id,
        tenant_id=tenant_id,
        at=at,
        dry_run=dry_run,
        counts=tuple(counts),
    )


class RetentionWorker:
    """Transactional retention sweep runner for PostgreSQL 16."""

    def sweep_via_psql(
        self,
        db: Any,
        tenant_id: str,
        at: datetime,
        *,
        run_id: str | None = None,
        dry_run: bool = True,
    ) -> SweepOutcome:
        """Run one tenant sweep in a single transaction via PsqlRunner-compatible db.run."""
        utc_at = _validate_utc(at)
        tid = _validate_uuid(tenant_id, field_name="tenant_id")
        rid, sql = build_sweep_sql(tid, utc_at, run_id=run_id, dry_run=dry_run)
        out = db.run(sql, single_transaction=True)
        if not isinstance(out, str):
            raise RetentionWorkerError(f"unexpected db.run output type: {type(out).__name__}")
        return parse_sweep_lines(
            out.splitlines(),
            run_id=rid,
            tenant_id=tid,
            at=utc_at,
            dry_run=dry_run,
        )

    def sweep_db(
        self,
        conn: Any,
        tenant_id: str,
        at: datetime,
        *,
        run_id: str | None = None,
        dry_run: bool = True,
    ) -> SweepOutcome:
        """Run one tenant sweep inside a transaction without closing conn."""
        tid = _validate_uuid(tenant_id, field_name="tenant_id")
        utc_at = _validate_utc(at)
        rid = _validate_uuid(run_id, field_name="run_id") if run_id is not None else str(uuid.uuid4())
        if not isinstance(dry_run, bool):
            raise RetentionWorkerError("dry_run must be a bool")

        tx_ctx = conn.transaction() if hasattr(conn, "transaction") else nullcontext(conn)
        with tx_ctx:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE uad_retention_worker;")
                cur.execute("SELECT set_config('uad.tenant_id', %s, true);", (tid,))
                cur.execute(
                    """
                    SELECT record_class, action, record_count
                      FROM user_data.retention_sweep(%s::uuid, %s::timestamptz, %s::uuid, %s::boolean);
                    """,
                    (tid, utc_at.isoformat(), rid, dry_run),
                )
                rows = cur.fetchall()
                cur.execute("RESET ROLE;")
        counts = tuple(SweepCount(str(r[0]), str(r[1]), int(r[2])) for r in rows)
        return SweepOutcome(run_id=rid, tenant_id=tid, at=utc_at, dry_run=dry_run, counts=counts)
