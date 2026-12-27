"""Tests for E13-02 auth identity resolution, bounded key rollover, and non-leaking denials."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.api.auth.identity.errors import validate_error_envelope  # noqa: E402
from services.api.auth.identity import (  # noqa: E402
    CollectorServicePrincipal,
    IdentityRecord,
    IdentityResolutionError,
    InteractiveUserPrincipal,
    PrincipalResolver,
    PrincipalType,
    SigningKeyRecord,
    StubIdentityStore,
    authorize_principal,
    sign_identity_token,
)

FIXTURES_PATH = Path(__file__).resolve().with_name("fixtures.json")
REQ_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class TestAuthIdentityResolver(unittest.TestCase):
    """Positive and negative tests for session/collector resolution and authorization."""

    def setUp(self) -> None:
        self.fixtures = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
        self.now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.issuer = self.fixtures["issuer"]
        self.audience = self.fixtures["audience"]
        self.tenant_a = self.fixtures["tenants"]["tenant_a"]
        self.tenant_b = self.fixtures["tenants"]["tenant_b"]
        self.device_a = self.fixtures["devices"]["device_a"]
        self.device_b = self.fixtures["devices"]["device_b"]

        self.active_secret = b"synthetic-active-signing-key-32b"
        self.rollover_secret = b"synthetic-rollover-signing-k-32b"
        self.retired_secret = b"synthetic-retired-signing-ky-32b"

        self.keyring = {
            "kid-active": SigningKeyRecord(
                kid="kid-active",
                secret=self.active_secret,
                not_before=self.now - timedelta(hours=1),
                expires_at=self.now + timedelta(hours=24),
                rollover_grace_seconds=900,
            ),
            "kid-rollover": SigningKeyRecord(
                kid="kid-rollover",
                secret=self.rollover_secret,
                not_before=self.now - timedelta(hours=24),
                expires_at=self.now - timedelta(minutes=10),
                rollover_grace_seconds=1800,
            ),
            "kid-retired": SigningKeyRecord(
                kid="kid-retired",
                secret=self.retired_secret,
                not_before=self.now - timedelta(hours=48),
                expires_at=self.now - timedelta(hours=2),
                rollover_grace_seconds=600,
            ),
        }

        self.store = StubIdentityStore(
            {
                "sess-synthetic-01": IdentityRecord(
                    credential_id="sess-synthetic-01",
                    principal_type=PrincipalType.INTERACTIVE_USER,
                    tenant_id=self.tenant_a,
                    subject_id="synthetic-user-01",
                ),
                "cred-synthetic-01": IdentityRecord(
                    credential_id="cred-synthetic-01",
                    principal_type=PrincipalType.COLLECTOR_SERVICE,
                    tenant_id=self.tenant_a,
                    device_id=self.device_a,
                ),
            }
        )

        self.resolver = PrincipalResolver(
            expected_issuer=self.issuer,
            expected_audience=self.audience,
            keyring=self.keyring,
            identity_store=self.store,
            max_clock_skew_seconds=30,
            max_rollover_grace_seconds=3600,
        )

    def _base_claims(self, base: dict, *, offset_exp: int = 600) -> dict:
        return {
            **base,
            "iss": self.issuer,
            "aud": self.audience,
            "iat": int(self.now.timestamp()) - 60,
            "exp": int(self.now.timestamp()) + offset_exp,
        }

    def _assert_non_leaking_error(
        self,
        err: IdentityResolutionError,
        *,
        expected_code: str,
        expected_audit_reason: str,
        forbidden_substrings: tuple[str, ...] = (),
    ) -> None:
        self.assertEqual(err.error_code, expected_code)
        self.assertEqual(err.audit_reason, expected_audit_reason)
        envelope = err.to_error_envelope(REQ_ID)
        validate_error_envelope(envelope)
        serialized = json.dumps(envelope)
        self.assertNotIn(expected_audit_reason, serialized)
        for secret_hint in forbidden_substrings:
            self.assertNotIn(secret_hint, serialized)

    def test_resolves_interactive_user_and_collector_principals(self) -> None:
        user_token = sign_identity_token(
            self._base_claims(self.fixtures["interactive_session"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        user_principal = self.resolver.resolve(user_token, now=self.now)
        self.assertIsInstance(user_principal, InteractiveUserPrincipal)
        self.assertEqual(user_principal.principal_type, PrincipalType.INTERACTIVE_USER)
        self.assertEqual(user_principal.tenant_id, self.tenant_a)
        self.assertIn("tenant:read", user_principal.scopes)

        collector_token = sign_identity_token(
            self._base_claims(self.fixtures["collector_credential"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        collector_principal = self.resolver.resolve(collector_token, now=self.now)
        self.assertIsInstance(collector_principal, CollectorServicePrincipal)
        self.assertEqual(collector_principal.principal_type, PrincipalType.COLLECTOR_SERVICE)
        self.assertEqual(collector_principal.device_id, self.device_a)

    def test_bounded_key_rollover_accepts_within_grace_and_rejects_retired(self) -> None:
        claims = self._base_claims(self.fixtures["interactive_session"])
        rollover_token = sign_identity_token(
            claims, kid="kid-rollover", secret=self.rollover_secret
        )
        principal = self.resolver.resolve(rollover_token, now=self.now)
        self.assertIsInstance(principal, InteractiveUserPrincipal)

        retired_token = sign_identity_token(
            claims, kid="kid-retired", secret=self.retired_secret
        )
        with self.assertRaises(IdentityResolutionError) as ctx:
            self.resolver.resolve(retired_token, now=self.now)
        self._assert_non_leaking_error(
            ctx.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="key_rollover_expired",
            forbidden_substrings=("kid-retired", "rollover"),
        )

    def test_denies_expired_and_wrong_audience_without_leaking_details(self) -> None:
        expired_claims = self._base_claims(
            self.fixtures["interactive_session"], offset_exp=-120
        )
        expired_token = sign_identity_token(
            expired_claims, kid="kid-active", secret=self.active_secret
        )
        with self.assertRaises(IdentityResolutionError) as ctx1:
            self.resolver.resolve(expired_token, now=self.now)
        self._assert_non_leaking_error(
            ctx1.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="token_expired",
            forbidden_substrings=("expired", "exp", "sess-synthetic-01"),
        )

        wrong_aud_claims = self._base_claims(self.fixtures["collector_credential"])
        wrong_aud_claims["aud"] = "https://wrong-service.synthetic.invalid"
        wrong_aud_token = sign_identity_token(
            wrong_aud_claims, kid="kid-active", secret=self.active_secret
        )
        with self.assertRaises(IdentityResolutionError) as ctx2:
            self.resolver.resolve(wrong_aud_token, now=self.now)
        self._assert_non_leaking_error(
            ctx2.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="audience_mismatch",
            forbidden_substrings=("wrong-service", "audience", "cred-synthetic-01"),
        )

    def test_denies_revoked_credential_and_failed_lookup(self) -> None:
        self.store.revoke("cred-synthetic-01")
        collector_token = sign_identity_token(
            self._base_claims(self.fixtures["collector_credential"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        with self.assertRaises(IdentityResolutionError) as ctx1:
            self.resolver.resolve(collector_token, now=self.now)
        self._assert_non_leaking_error(
            ctx1.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="credential_revoked",
            forbidden_substrings=("revoked", "cred-synthetic-01"),
        )

        # Fail closed on lookup failure
        self.store.fail_lookup = True
        user_token = sign_identity_token(
            self._base_claims(self.fixtures["interactive_session"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        with self.assertRaises(IdentityResolutionError) as ctx2:
            self.resolver.resolve(user_token, now=self.now)
        self._assert_non_leaking_error(
            ctx2.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="identity_lookup_failed",
            forbidden_substrings=("Simulated identity store", "lookup"),
        )

    def test_rejects_mixed_interactive_and_collector_claims(self) -> None:
        mixed_claims = self._base_claims(self.fixtures["interactive_session"])
        mixed_claims["device_id"] = self.device_a
        mixed_token = sign_identity_token(
            mixed_claims, kid="kid-active", secret=self.active_secret
        )
        with self.assertRaises(IdentityResolutionError) as ctx:
            self.resolver.resolve(mixed_token, now=self.now)
        self._assert_non_leaking_error(
            ctx.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="mixed_principal_claims",
            forbidden_substrings=("device_id", "mixed"),
        )

    def test_tenant_mismatch_missing_scopes_and_principal_type_distinction(self) -> None:
        user_token = sign_identity_token(
            self._base_claims(self.fixtures["interactive_session"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        user_principal = self.resolver.resolve(user_token, now=self.now)

        collector_token = sign_identity_token(
            self._base_claims(self.fixtures["collector_credential"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        collector_principal = self.resolver.resolve(collector_token, now=self.now)

        # Positive authorization
        authorize_principal(
            user_principal,
            allowed_principal_types={PrincipalType.INTERACTIVE_USER},
            required_tenant_id=self.tenant_a,
            required_scopes={"tenant:read"},
        )
        authorize_principal(
            collector_principal,
            allowed_principal_types={PrincipalType.COLLECTOR_SERVICE},
            required_tenant_id=self.tenant_a,
            required_scopes={"ingest:write"},
            required_device_id=self.device_a,
        )

        # Negative: tenant mismatch
        with self.assertRaises(IdentityResolutionError) as err_tenant:
            authorize_principal(
                user_principal,
                required_tenant_id=self.tenant_b,
                required_scopes={"tenant:read"},
            )
        self._assert_non_leaking_error(
            err_tenant.exception,
            expected_code="UAD_AUTH_TENANT_MISMATCH",
            expected_audit_reason="tenant_mismatch",
            forbidden_substrings=(self.tenant_a, self.tenant_b),
        )

        # Negative: missing scope
        with self.assertRaises(IdentityResolutionError) as err_scope:
            authorize_principal(
                user_principal,
                required_tenant_id=self.tenant_a,
                required_scopes={"privacy:delete"},
            )
        self._assert_non_leaking_error(
            err_scope.exception,
            expected_code="UAD_AUTH_FORBIDDEN",
            expected_audit_reason="missing_required_scopes",
            forbidden_substrings=("privacy:delete",),
        )

        # Negative: interactive user cannot use collector-only endpoint, and vice versa
        with self.assertRaises(IdentityResolutionError) as err_kind1:
            authorize_principal(
                user_principal,
                allowed_principal_types={PrincipalType.COLLECTOR_SERVICE},
                required_tenant_id=self.tenant_a,
            )
        self._assert_non_leaking_error(
            err_kind1.exception,
            expected_code="UAD_AUTH_FORBIDDEN",
            expected_audit_reason="principal_type_not_allowed",
            forbidden_substrings=("collector_service", "interactive_user"),
        )

        with self.assertRaises(IdentityResolutionError) as err_kind2:
            authorize_principal(
                collector_principal,
                allowed_principal_types={PrincipalType.INTERACTIVE_USER},
                required_tenant_id=self.tenant_a,
            )
        self._assert_non_leaking_error(
            err_kind2.exception,
            expected_code="UAD_AUTH_FORBIDDEN",
            expected_audit_reason="principal_type_not_allowed",
            forbidden_substrings=("collector_service", "interactive_user"),
        )

        # Negative: collector device mismatch
        with self.assertRaises(IdentityResolutionError) as err_dev:
            authorize_principal(
                collector_principal,
                allowed_principal_types={PrincipalType.COLLECTOR_SERVICE},
                required_tenant_id=self.tenant_a,
                required_device_id=self.device_b,
            )
        self._assert_non_leaking_error(
            err_dev.exception,
            expected_code="UAD_AUTH_FORBIDDEN",
            expected_audit_reason="device_id_mismatch",
            forbidden_substrings=(self.device_a, self.device_b),
        )

    def _sign_raw_payload(self, payload_bytes: bytes) -> str:
        def _b64url(data: bytes) -> str:
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

        header = {"alg": "HS256", "typ": "UAD+JWT", "kid": "kid-active"}
        header_b64 = _b64url(
            json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        payload_b64 = _b64url(payload_bytes)
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        sig = hmac.new(self.active_secret, signing_input, hashlib.sha256).digest()
        return f"{header_b64}.{payload_b64}.{_b64url(sig)}"

    def test_rejects_non_finite_out_of_range_and_boolean_temporal_claims(self) -> None:
        base_interactive = self._base_claims(self.fixtures["interactive_session"])
        base_collector = self._base_claims(self.fixtures["collector_credential"])

        raw_exp_1e309 = (
            json.dumps({**base_interactive, "exp": "__RAW__"}, separators=(",", ":"))
            .replace('"__RAW__"', "1e309")
            .encode("utf-8")
        )
        raw_nbf_1e309 = (
            json.dumps({**base_interactive, "nbf": "__RAW__"}, separators=(",", ":"))
            .replace('"__RAW__"', "1e309")
            .encode("utf-8")
        )

        cases: list[tuple[str, str, str]] = [
            ("exp_nan", sign_identity_token({**base_interactive, "exp": float("nan")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_pos_inf", sign_identity_token({**base_interactive, "exp": float("inf")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_neg_inf", sign_identity_token({**base_interactive, "exp": float("-inf")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_1e20", sign_identity_token({**base_interactive, "exp": 1e20}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_neg_1e20", sign_identity_token({**base_interactive, "exp": -1e20}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_huge_int", sign_identity_token({**base_interactive, "exp": 10**400}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_raw_1e309", self._sign_raw_payload(raw_exp_1e309), "missing_temporal_claims"),
            ("exp_true", sign_identity_token({**base_interactive, "exp": True}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("exp_false", sign_identity_token({**base_interactive, "exp": False}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_nan", sign_identity_token({**base_interactive, "iat": float("nan")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_pos_inf", sign_identity_token({**base_interactive, "iat": float("inf")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_neg_inf", sign_identity_token({**base_interactive, "iat": float("-inf")}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_1e20", sign_identity_token({**base_interactive, "iat": 1e20}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_neg_1e20", sign_identity_token({**base_interactive, "iat": -1e20}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_huge_int", sign_identity_token({**base_interactive, "iat": 10**400}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_true", sign_identity_token({**base_interactive, "iat": True}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("iat_false", sign_identity_token({**base_interactive, "iat": False}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("nbf_nan", sign_identity_token({**base_interactive, "nbf": float("nan")}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_pos_inf", sign_identity_token({**base_interactive, "nbf": float("inf")}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_neg_inf", sign_identity_token({**base_interactive, "nbf": float("-inf")}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_1e20", sign_identity_token({**base_interactive, "nbf": 1e20}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_neg_1e20", sign_identity_token({**base_interactive, "nbf": -1e20}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_huge_int", sign_identity_token({**base_interactive, "nbf": 10**400}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_raw_1e309", self._sign_raw_payload(raw_nbf_1e309), "token_not_yet_valid"),
            ("nbf_true", sign_identity_token({**base_interactive, "nbf": True}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("nbf_false", sign_identity_token({**base_interactive, "nbf": False}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("collector_nbf_nan", sign_identity_token({**base_collector, "nbf": float("nan")}, kid="kid-active", secret=self.active_secret), "token_not_yet_valid"),
            ("collector_iat_false", sign_identity_token({**base_collector, "iat": False}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
            ("collector_exp_1e20", sign_identity_token({**base_collector, "exp": 1e20}, kid="kid-active", secret=self.active_secret), "missing_temporal_claims"),
        ]

        for label, token, expected_reason in cases:
            with self.subTest(case=label):
                with self.assertRaises(IdentityResolutionError) as ctx:
                    self.resolver.resolve(token, now=self.now)
                self._assert_non_leaking_error(
                    ctx.exception,
                    expected_code="UAD_AUTH_UNAUTHENTICATED",
                    expected_audit_reason=expected_reason,
                    forbidden_substrings=("NaN", "Infinity", "sess-synthetic-01", "cred-synthetic-01"),
                )

    def test_rejects_boolean_exp_even_at_unix_epoch(self) -> None:
        epoch_now = datetime(1970, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        epoch_resolver = PrincipalResolver(
            expected_issuer=self.issuer,
            expected_audience=self.audience,
            keyring={
                "kid-active": SigningKeyRecord(
                    kid="kid-active",
                    secret=self.active_secret,
                    not_before=epoch_now - timedelta(hours=1),
                    expires_at=epoch_now + timedelta(hours=24),
                )
            },
            identity_store=self.store,
        )
        token = sign_identity_token(
            {
                **self._base_claims(self.fixtures["interactive_session"]),
                "iat": 0,
                "exp": True,
            },
            kid="kid-active",
            secret=self.active_secret,
        )
        with self.assertRaises(IdentityResolutionError) as ctx:
            epoch_resolver.resolve(token, now=epoch_now)
        self._assert_non_leaking_error(
            ctx.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="missing_temporal_claims",
            forbidden_substrings=("exp", "sess-synthetic-01"),
        )

    def test_accepts_finite_float_temporal_claims(self) -> None:
        now_ts = self.now.timestamp()
        claims = {
            **self._base_claims(self.fixtures["interactive_session"]),
            "iat": now_ts - 60.5,
            "nbf": now_ts - 5.25,
            "exp": now_ts + 600.75,
        }
        token = sign_identity_token(claims, kid="kid-active", secret=self.active_secret)
        principal = self.resolver.resolve(token, now=self.now)
        self.assertIsInstance(principal, InteractiveUserPrincipal)
        self.assertEqual(
            principal.issued_at, datetime.fromtimestamp(now_ts - 60.5, tz=timezone.utc)
        )
        self.assertEqual(
            principal.expires_at, datetime.fromtimestamp(now_ts + 600.75, tz=timezone.utc)
        )

    def test_fails_closed_on_recursion_error_during_token_decode(self) -> None:
        token = sign_identity_token(
            self._base_claims(self.fixtures["interactive_session"]),
            kid="kid-active",
            secret=self.active_secret,
        )
        with mock.patch(
            "services.api.auth.identity.resolver.json.loads",
            side_effect=RecursionError("maximum recursion depth exceeded"),
        ):
            with self.assertRaises(IdentityResolutionError) as ctx:
                self.resolver.resolve(token, now=self.now)
        self._assert_non_leaking_error(
            ctx.exception,
            expected_code="UAD_AUTH_UNAUTHENTICATED",
            expected_audit_reason="token_decode_failed",
            forbidden_substrings=("recursion", "RecursionError"),
        )


if __name__ == "__main__":
    unittest.main()
