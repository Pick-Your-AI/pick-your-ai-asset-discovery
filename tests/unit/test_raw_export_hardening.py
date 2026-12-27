"""Unit tests for RawExportWorker execution-time checks and receipt timestamp bounds."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any, Iterator
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "packages") not in sys.path:
    sys.path.insert(0, str(ROOT / "packages"))

from services.api.auth.identity.models import InteractiveUserPrincipal  # noqa: E402
from services.runtime.raw_export import (  # noqa: E402
    HARD_ROW_CAP,
    TARGET_RAW_ENVELOPES,
    TARGET_RAW_OBSERVATIONS,
    AsyncRawExportService,
    RawExportError,
    RawExportRequest,
    RawExportWorker,
    _parse_iso_ts,
)

TENANT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
DEVICE_A = "11111111-1111-4111-8111-111111111111"
SOURCE_A = "33333333-3333-4333-8333-333333333333"
ENV_1 = "44444444-4444-4444-8444-444444444441"
ENV_2 = "44444444-4444-4444-8444-444444444442"
ENV_3 = "44444444-4444-4444-8444-444444444443"
SUBJECT_A = "synthetic-subject-hardening-01"
MEMBER_A = "11111111-1111-4111-8111-1111111111a1"
REQ_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
FIXED_NOW = datetime(2026, 10, 20, 12, 5, 0, tzinfo=timezone.utc)
CURSOR_SECRET = b"synthetic-hardening-cursor-key32"


def _principal(
    *,
    tenant_id: str = TENANT_A,
    subject_id: str = SUBJECT_A,
) -> InteractiveUserPrincipal:
    return InteractiveUserPrincipal(
        principal_id=f"user:{subject_id}",
        subject_id=subject_id,
        tenant_id=tenant_id,
        session_id="sess-hardening-01",
        auth_method="oidc",
        scopes=frozenset({"tenant:read", "privacy:export"}),
        issuer="https://auth.uad.invalid",
        audience="uad-api",
        issued_at=FIXED_NOW - timedelta(minutes=5),
        expires_at=FIXED_NOW + timedelta(hours=1),
    )


def _envelope_row(
    envelope_id: str,
    *,
    observed_at: Any,
    ingested_at: Any,
    record_id: str = "rec-1",
    raw_value: dict[str, Any] | None = None,
) -> tuple[Any, ...]:
    return (
        envelope_id,
        TENANT_A,
        DEVICE_A,
        SOURCE_A,
        record_id,
        observed_at,
        ingested_at,
        "1.0.0",
        "1.0.0",
        raw_value if raw_value is not None else {"marker": f"secret-payload-{record_id}"},
        "a" * 64,
    )


def _observation_row(
    envelope_id: str,
    *,
    observed_at: Any,
    ingested_at: Any,
    record_id: str = "obs-1",
) -> tuple[Any, ...]:
    return (
        envelope_id,
        TENANT_A,
        DEVICE_A,
        SOURCE_A,
        record_id,
        observed_at,
        ingested_at,
        "1.0.0",
        "1.0.0",
        "application/json",
        32,
        "b" * 64,
        "aes-256-gcm",
        "kms://local-test/key-1",
        b"\x01" * 12,
        "postgres_inline",
        b"synthetic-cipher-bytes",
        None,
        ingested_at,
        None,
        None,
    )


class _StubCursor:
    def __init__(self, tx: "_StubTxManager") -> None:
        self._tx = tx
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_StubCursor":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        del params
        normalized = " ".join(sql.split())
        if normalized.startswith("SET LOCAL ROLE ") or "set_config('uad.tenant_id'" in normalized:
            return
        if "FROM user_data.device_associations" in normalized:
            self._rows = [(DEVICE_A, FIXED_NOW - timedelta(days=1))]
            return
        if "FROM user_data.raw_envelopes" in normalized:
            self._rows = list(self._tx.envelope_rows)
            return
        if "FROM user_data.raw_observations" in normalized:
            self._rows = list(self._tx.observation_rows)
            return
        raise AssertionError(f"Unexpected SQL: {normalized}")

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _StubConn:
    def __init__(self, tx: "_StubTxManager") -> None:
        self._tx = tx

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield

    def cursor(self) -> _StubCursor:
        return _StubCursor(self._tx)


class _StubTxManager:
    def __init__(
        self,
        *,
        envelope_rows: list[tuple[Any, ...]] | None = None,
        observation_rows: list[tuple[Any, ...]] | None = None,
    ) -> None:
        self.envelope_rows = list(envelope_rows or [])
        self.observation_rows = list(observation_rows or [])
        self.connection_acquires = 0

    @contextmanager
    def _acquire_connection(self) -> Iterator[_StubConn]:
        self.connection_acquires += 1
        yield _StubConn(self)


class RawExportWorkerPolicyGateTests(unittest.TestCase):
    def _build_default_tx(self) -> _StubTxManager:
        ts = datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc)
        return _StubTxManager(
            envelope_rows=[_envelope_row(ENV_1, observed_at=ts, ingested_at=ts)],
            observation_rows=[_observation_row(ENV_1, observed_at=ts, ingested_at=ts)],
        )

    def test_worker_denies_queued_job_after_consent_withdrawal(self) -> None:
        for target in (TARGET_RAW_ENVELOPES, TARGET_RAW_OBSERVATIONS):
            with self.subTest(target=target):
                tx = self._build_default_tx()
                audit_sink: list[dict[str, Any]] = []
                consent_active = True
                svc = AsyncRawExportService(
                    tx,
                    cursor_secret=CURSOR_SECRET,
                    clock=lambda: FIXED_NOW,
                    audit_sink=audit_sink,
                    consent_check=lambda tid, sid: consent_active and tid == TENANT_A and sid == SUBJECT_A,
                    subject_member_map={SUBJECT_A: MEMBER_A},
                )
                job = svc.submit_export_job(
                    _principal(),
                    RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, target=target, request_id=REQ_ID),
                )
                self.assertEqual(tx.connection_acquires, 0)

                consent_active = False
                worker = RawExportWorker(svc)
                with self.assertRaises(RawExportError) as ctx_err:
                    worker.run_job(job)

                err = ctx_err.exception
                self.assertEqual(err.error_code, "UAD_AUTH_FORBIDDEN")
                self.assertEqual(err.http_status, 403)
                self.assertEqual(err.audit_reason, "consent_withdrawn_or_fenced")
                self.assertEqual(tx.connection_acquires, 0)

                self.assertEqual(svc.metrics.count(outcome="queued", target=target), 1)
                self.assertEqual(
                    svc.metrics.count(outcome="denied", target=target, error_code="UAD_AUTH_FORBIDDEN"),
                    1,
                )
                self.assertEqual(svc.metrics.count(outcome="completed", target=target), 0)
                self.assertEqual(svc.metrics.validate(), [])

                self.assertEqual(len(audit_sink), 1)
                event = audit_sink[0]
                self.assertEqual(event["event_type"], "raw_export.denied")
                self.assertEqual(event["outcome"], "denied")
                self.assertEqual(event["actor_category"], "interactive_user")
                self.assertEqual(event["correlation_id"], REQ_ID)
                self.assertEqual(event["metadata"]["target"], target)
                self.assertEqual(event["metadata"]["denial_reason"], "consent_withdrawn_or_fenced")

                serialized = json.dumps(audit_sink)
                self.assertNotIn(TENANT_A, serialized)
                self.assertNotIn(SUBJECT_A, serialized)
                self.assertNotIn("secret-payload", serialized)

                problem = err.to_problem(REQ_ID)
                self.assertEqual(problem["status"], 403)
                self.assertEqual(problem["code"], "UAD_AUTH_FORBIDDEN")
                self.assertEqual(problem["details"], {})
                self.assertNotIn("consent_withdrawn_or_fenced", json.dumps(problem))

    def test_worker_denies_queued_job_after_tenant_freeze(self) -> None:
        for target in (TARGET_RAW_ENVELOPES, TARGET_RAW_OBSERVATIONS):
            with self.subTest(target=target):
                tx = self._build_default_tx()
                audit_sink: list[dict[str, Any]] = []
                export_frozen = False
                svc = AsyncRawExportService(
                    tx,
                    cursor_secret=CURSOR_SECRET,
                    clock=lambda: FIXED_NOW,
                    audit_sink=audit_sink,
                    export_frozen_check=lambda tid: export_frozen and tid == TENANT_A,
                    subject_member_map={SUBJECT_A: MEMBER_A},
                )
                job = svc.submit_export_job(
                    _principal(),
                    RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, target=target, request_id=REQ_ID),
                )

                export_frozen = True
                worker = RawExportWorker(svc)
                with self.assertRaises(RawExportError) as ctx_err:
                    worker.run_job(job)

                err = ctx_err.exception
                self.assertEqual(err.error_code, "UAD_AUTH_FORBIDDEN")
                self.assertEqual(err.http_status, 403)
                self.assertEqual(err.audit_reason, "tenant_exports_frozen")
                self.assertEqual(tx.connection_acquires, 0)
                self.assertEqual(
                    svc.metrics.count(outcome="denied", target=target, error_code="UAD_AUTH_FORBIDDEN"),
                    1,
                )
                self.assertEqual(svc.metrics.validate(), [])
                self.assertEqual(len(audit_sink), 1)
                self.assertEqual(audit_sink[0]["event_type"], "raw_export.denied")
                self.assertEqual(audit_sink[0]["metadata"]["denial_reason"], "tenant_exports_frozen")
                self.assertNotIn(TENANT_A, json.dumps(audit_sink))
                self.assertNotIn(SUBJECT_A, json.dumps(audit_sink))

    def test_worker_freeze_precedence_and_recovery_when_restored(self) -> None:
        tx = self._build_default_tx()
        audit_sink: list[dict[str, Any]] = []
        export_frozen = False
        consent_active = True
        svc = AsyncRawExportService(
            tx,
            cursor_secret=CURSOR_SECRET,
            clock=lambda: FIXED_NOW,
            audit_sink=audit_sink,
            export_frozen_check=lambda _tid: export_frozen,
            consent_check=lambda _tid, _sid: consent_active,
            subject_member_map={SUBJECT_A: MEMBER_A},
        )
        job = svc.submit_export_job(
            _principal(),
            RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, request_id=REQ_ID),
        )
        worker = RawExportWorker(svc)

        # Both frozen and consent withdrawn -> tenant freeze matches submit-time precedence.
        export_frozen = True
        consent_active = False
        with self.assertRaises(RawExportError) as both_err:
            worker.run_job(job)
        self.assertEqual(both_err.exception.audit_reason, "tenant_exports_frozen")
        self.assertEqual(tx.connection_acquires, 0)

        # Unfrozen while consent still withdrawn -> consent gate blocks execution.
        export_frozen = False
        with self.assertRaises(RawExportError) as consent_err:
            worker.run_job(job)
        self.assertEqual(consent_err.exception.audit_reason, "consent_withdrawn_or_fenced")
        self.assertEqual(tx.connection_acquires, 0)

        # Once consent is restored and tenant is not frozen, queued job completes cleanly.
        consent_active = True
        res = worker.run_job(job)
        self.assertEqual(res.receipt.row_count, 1)
        self.assertEqual(svc.metrics.count(outcome="denied", error_code="UAD_AUTH_FORBIDDEN"), 2)
        self.assertEqual(svc.metrics.count(outcome="completed", target=TARGET_RAW_ENVELOPES), 1)
        self.assertEqual(svc.metrics.validate(), [])

    def test_worker_rejects_bool_non_int_and_out_of_range_limits(self) -> None:
        tx = self._build_default_tx()
        audit_sink: list[dict[str, Any]] = []
        svc = AsyncRawExportService(
            tx,
            cursor_secret=CURSOR_SECRET,
            clock=lambda: FIXED_NOW,
            audit_sink=audit_sink,
            subject_member_map={SUBJECT_A: MEMBER_A},
        )
        valid_job = svc.submit_export_job(
            _principal(),
            RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, request_id=REQ_ID),
        )
        worker = RawExportWorker(svc)

        for bad_type_limit in (True, False, 1.5, "10", None):
            with self.subTest(limit=bad_type_limit):
                tampered = replace(valid_job, context=replace(valid_job.context, limit=bad_type_limit))
                with self.assertRaises(RawExportError) as ctx_err:
                    worker.run_job(tampered)
                self.assertEqual(ctx_err.exception.error_code, "UAD_REQ_INVALID_FORMAT")
                self.assertEqual(ctx_err.exception.http_status, 400)
                self.assertEqual(ctx_err.exception.audit_reason, "export_limit_must_be_int")

        for bad_bound_limit in (0, -5, HARD_ROW_CAP + 1):
            with self.subTest(limit=bad_bound_limit):
                tampered = replace(valid_job, context=replace(valid_job.context, limit=bad_bound_limit))
                with self.assertRaises(RawExportError) as ctx_err:
                    worker.run_job(tampered)
                self.assertEqual(ctx_err.exception.error_code, "UAD_REQ_INVALID_FORMAT")
                self.assertEqual(ctx_err.exception.http_status, 400)
                self.assertEqual(ctx_err.exception.audit_reason, "export_bound_exceeded")

        self.assertEqual(tx.connection_acquires, 0)
        self.assertEqual(
            svc.metrics.count(outcome="denied", target=TARGET_RAW_ENVELOPES, error_code="UAD_REQ_INVALID_FORMAT"),
            8,
        )
        self.assertEqual(len(audit_sink), 8)
        self.assertEqual(svc.metrics.validate(), [])

    def test_worker_rejects_unbound_and_tampered_job_contexts(self) -> None:
        tx = self._build_default_tx()
        audit_sink: list[dict[str, Any]] = []
        svc = AsyncRawExportService(
            tx,
            cursor_secret=CURSOR_SECRET,
            clock=lambda: FIXED_NOW,
            audit_sink=audit_sink,
            subject_member_map={SUBJECT_A: MEMBER_A},
        )
        valid_job = svc.submit_export_job(
            _principal(),
            RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, request_id=REQ_ID),
        )
        worker = RawExportWorker(svc)

        with self.assertRaises(RawExportError) as unbound_err:
            worker.run_job(None)  # type: ignore[arg-type]
        self.assertEqual(unbound_err.exception.error_code, "UAD_AUTH_FORBIDDEN")
        self.assertEqual(unbound_err.exception.audit_reason, "unbound_export_job")

        bad_target = replace(valid_job, context=replace(valid_job.context, target="other_table"))
        with self.assertRaises(RawExportError) as target_err:
            worker.run_job(bad_target)
        self.assertEqual(target_err.exception.error_code, "UAD_REQ_INVALID_FORMAT")
        self.assertEqual(target_err.exception.audit_reason, "unsupported_export_target")

        bad_subject = replace(valid_job, context=replace(valid_job.context, subject_id="   "))
        with self.assertRaises(RawExportError) as subject_err:
            worker.run_job(bad_subject)
        self.assertEqual(subject_err.exception.error_code, "UAD_AUTH_FORBIDDEN")
        self.assertEqual(subject_err.exception.audit_reason, "missing_subject_id")

        non_str_subject = replace(valid_job, context=replace(valid_job.context, subject_id=123))  # type: ignore[arg-type]
        with self.assertRaises(RawExportError) as non_str_err:
            worker.run_job(non_str_subject)
        self.assertEqual(non_str_err.exception.error_code, "UAD_AUTH_FORBIDDEN")
        self.assertEqual(non_str_err.exception.audit_reason, "missing_subject_id")

        bad_tenant = replace(valid_job, context=replace(valid_job.context, tenant_id="not-a-uuid"))
        with self.assertRaises(RawExportError) as tenant_err:
            worker.run_job(bad_tenant)
        self.assertEqual(tenant_err.exception.error_code, "UAD_AUTH_FORBIDDEN")

        self.assertEqual(tx.connection_acquires, 0)
        self.assertEqual(svc.metrics.count(outcome="denied"), 5)
        self.assertEqual(len(audit_sink), 5)
        self.assertEqual(svc.metrics.validate(), [])


class RawExportReceiptTimestampRangeTests(unittest.TestCase):
    def _run_export(
        self,
        *,
        envelope_rows: list[tuple[Any, ...]] | None = None,
        observation_rows: list[tuple[Any, ...]] | None = None,
        target: str = TARGET_RAW_ENVELOPES,
    ):
        tx = _StubTxManager(envelope_rows=envelope_rows, observation_rows=observation_rows)
        svc = AsyncRawExportService(
            tx,
            cursor_secret=CURSOR_SECRET,
            clock=lambda: FIXED_NOW,
            subject_member_map={SUBJECT_A: MEMBER_A},
        )
        job = svc.submit_export_job(
            _principal(),
            RawExportRequest(tenant_id=TENANT_A, subject_id=SUBJECT_A, target=target, request_id=REQ_ID),
        )
        return RawExportWorker(svc).run_job(job)

    def test_mixed_fractional_and_whole_utc_datetimes_preserve_chronological_order(self) -> None:
        t_fractional = datetime(2026, 10, 20, 12, 0, 0, 500000, tzinfo=timezone.utc)
        t_whole = datetime(2026, 10, 20, 12, 0, 0, 0, tzinfo=timezone.utc)

        env_res = self._run_export(
            envelope_rows=[
                _envelope_row(ENV_1, observed_at=t_fractional, ingested_at=t_fractional, record_id="r1"),
                _envelope_row(ENV_2, observed_at=t_whole, ingested_at=t_whole, record_id="r2"),
            ],
            target=TARGET_RAW_ENVELOPES,
        )
        self.assertEqual(
            env_res.receipt.observed_at_range,
            {"min": "2026-10-20T12:00:00Z", "max": "2026-10-20T12:00:00.500000Z"},
        )
        self.assertEqual(
            env_res.receipt.ingested_at_range,
            {"min": "2026-10-20T12:00:00Z", "max": "2026-10-20T12:00:00.500000Z"},
        )
        self.assertLess(
            _parse_iso_ts(env_res.receipt.observed_at_range["min"]),
            _parse_iso_ts(env_res.receipt.observed_at_range["max"]),
        )
        self.assertLess(
            _parse_iso_ts(env_res.receipt.ingested_at_range["min"]),
            _parse_iso_ts(env_res.receipt.ingested_at_range["max"]),
        )

        obs_res = self._run_export(
            observation_rows=[
                _observation_row(ENV_1, observed_at=t_fractional, ingested_at=t_fractional, record_id="o1"),
                _observation_row(ENV_2, observed_at=t_whole, ingested_at=t_whole, record_id="o2"),
            ],
            target=TARGET_RAW_OBSERVATIONS,
        )
        self.assertEqual(
            obs_res.receipt.observed_at_range,
            {"min": "2026-10-20T12:00:00Z", "max": "2026-10-20T12:00:00.500000Z"},
        )
        self.assertEqual(
            obs_res.receipt.ingested_at_range,
            {"min": "2026-10-20T12:00:00Z", "max": "2026-10-20T12:00:00.500000Z"},
        )

    def test_mixed_fractional_precisions_and_non_utc_offsets(self) -> None:
        # 15:00+04:00 == 11:00Z (earliest)
        # 11:30:00.050000Z == 11:30:00.05Z (middle)
        # 07:45:00.5-04:00 == 11:45:00.5Z (latest)
        res = self._run_export(
            envelope_rows=[
                _envelope_row(
                    ENV_1,
                    observed_at="2026-10-20T07:45:00.5-04:00",
                    ingested_at="2026-10-20T12:00:00.5Z",
                    record_id="r1",
                ),
                _envelope_row(
                    ENV_2,
                    observed_at="2026-10-20T11:30:00.050000z",
                    ingested_at="2026-10-20T12:00:00.050000Z",
                    record_id="r2",
                ),
                _envelope_row(
                    ENV_3,
                    observed_at="2026-10-20T15:00:00+04:00",
                    ingested_at="2026-10-20T12:00:00Z",
                    record_id="r3",
                ),
            ]
        )
        self.assertEqual(
            res.receipt.observed_at_range,
            {
                "min": "2026-10-20T15:00:00+04:00",
                "max": "2026-10-20T07:45:00.5-04:00",
            },
        )
        self.assertEqual(
            res.receipt.ingested_at_range,
            {
                "min": "2026-10-20T12:00:00Z",
                "max": "2026-10-20T12:00:00.5Z",
            },
        )
        self.assertLess(
            _parse_iso_ts(res.receipt.observed_at_range["min"]),
            _parse_iso_ts(res.receipt.observed_at_range["max"]),
        )
        self.assertLess(
            _parse_iso_ts(res.receipt.ingested_at_range["min"]),
            _parse_iso_ts(res.receipt.ingested_at_range["max"]),
        )

    def test_empty_page_keeps_none_timestamp_ranges(self) -> None:
        res = self._run_export(envelope_rows=[])
        self.assertEqual(res.receipt.row_count, 0)
        self.assertIsNone(res.receipt.observed_at_range)
        self.assertIsNone(res.receipt.ingested_at_range)


if __name__ == "__main__":
    unittest.main()
