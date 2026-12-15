"""Unit tests for #2503 safe defaults in DashboardBffApp and runtime CLIs."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.dashboard_bff.server import DashboardBffApp, SESSION_COOKIE_NAME  # noqa: E402
from services.runtime import live_lab, pg_backend  # noqa: E402

TENANT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
TENANT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def test_dashboard_bff_defaults_fail_closed_without_cookie() -> None:
    app = DashboardBffApp(
        default_tenant_id=TENANT_A,
        authorized_tenants={TENANT_A, TENANT_B},
    )
    assert app.auto_provision_session is False
    assert app.cookie_secure is True

    for method, path in (
        ("GET", "/"),
        ("GET", "/inventory"),
        ("GET", "/catalog/hardware"),
        ("GET", "/search"),
        ("POST", "/bff/tenant"),
    ):
        resp = app.dispatch(method, path)
        assert resp.status == 401, (method, path, resp.status)
        assert "Set-Cookie" not in resp.headers
        assert app._sessions == {}

    assert app.dispatch("GET", "/healthz").status == 200
    assert app.dispatch("GET", "/readyz").status == 200
    assert app.dispatch("GET", "/static/styles.css").status == 200


def test_dashboard_bff_cookie_includes_secure_by_default_and_honors_override() -> None:
    app = DashboardBffApp(
        default_tenant_id=TENANT_A,
        authorized_tenants={TENANT_A, TENANT_B},
    )
    _, cookie_val = app.create_session(tenant_id=TENANT_A)
    swap = app.dispatch(
        "POST",
        "/bff/tenant",
        headers={
            "Cookie": f"{SESSION_COOKIE_NAME}={cookie_val}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        body=json.dumps({"tenant_id": TENANT_B}).encode("utf-8"),
    )
    assert swap.status == 200
    set_cookie = swap.headers["Set-Cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=Strict" in set_cookie
    assert "Path=/" in set_cookie
    assert "Secure" in set_cookie

    opt_in = DashboardBffApp(
        default_tenant_id=TENANT_A,
        authorized_tenants={TENANT_A},
        auto_provision_session=True,
    )
    inv = opt_in.dispatch("GET", "/inventory")
    assert inv.status == 200
    assert "Secure" in inv.headers["Set-Cookie"]

    local_http = DashboardBffApp(
        default_tenant_id=TENANT_A,
        authorized_tenants={TENANT_A},
        auto_provision_session=True,
        cookie_secure=False,
    )
    local_inv = local_http.dispatch("GET", "/inventory")
    assert local_inv.status == 200
    assert "Secure" not in local_inv.headers["Set-Cookie"]
    assert "HttpOnly" in local_inv.headers["Set-Cookie"]
    assert "SameSite=Strict" in local_inv.headers["Set-Cookie"]


def test_pg_backend_cli_defaults_to_loopback_and_disables_auto_provision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "UAD_HOST",
        "UAD_EMULATOR_HOST",
        "UAD_PORT",
        "UAD_DASHBOARD_AUTO_PROVISION_SESSION",
        "UAD_DASHBOARD_ALLOW_INSECURE_COOKIE",
    ):
        monkeypatch.delenv(var, raising=False)

    dash_calls: list[tuple[str, int, bool, bool]] = []
    monkeypatch.setattr(
        pg_backend,
        "_serve_dashboard_cli",
        lambda host, port, *, auto_provision_session=False, cookie_secure=True: (
            dash_calls.append((host, port, auto_provision_session, cookie_secure)) or 0
        ),
    )

    assert pg_backend._main_cli(["serve-dashboard"]) == 0
    assert (
        pg_backend._main_cli(
            [
                "serve-dashboard",
                "--host",
                "0.0.0.0",
                "--auto-provision-session",
                "--allow-insecure-http-cookie",
            ]
        )
        == 0
    )
    monkeypatch.setenv("UAD_DASHBOARD_AUTO_PROVISION_SESSION", "true")
    monkeypatch.setenv("UAD_DASHBOARD_ALLOW_INSECURE_COOKIE", "true")
    assert pg_backend._main_cli(["serve-dashboard"]) == 0
    assert dash_calls == [
        ("127.0.0.1", 8081, False, True),
        ("0.0.0.0", 8081, True, False),
        ("127.0.0.1", 8081, True, False),
    ]

    api_calls: list[tuple[str, int]] = []
    oidc_calls: list[tuple[str, int]] = []
    emu_calls: list[tuple[str, int, int, int]] = []
    monkeypatch.setattr(
        pg_backend,
        "_serve_api_or_ingest_cli",
        lambda host, port: api_calls.append((host, port)) or 0,
    )
    monkeypatch.setattr(
        pg_backend,
        "_serve_oidc_cli",
        lambda host, port: oidc_calls.append((host, port)) or 0,
    )
    monkeypatch.setattr(
        pg_backend,
        "_serve_emulators_cli",
        lambda host, b, f, fl: emu_calls.append((host, b, f, fl)) or 0,
    )

    assert pg_backend._main_cli(["serve-api"]) == 0
    assert pg_backend._main_cli(["serve-ingest-gateway"]) == 0
    assert pg_backend._main_cli(["serve-oidc"]) == 0
    assert pg_backend._main_cli(["serve-emulators"]) == 0
    assert api_calls == [("127.0.0.1", 8080), ("127.0.0.1", 8082)]
    assert oidc_calls == [("127.0.0.1", 8090)]
    assert emu_calls == [("127.0.0.1", 31416, 7396, 8443)]


def test_serve_dashboard_cli_wires_auto_provision_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import apps.dashboard_bff.server as bff_mod

    seen_apps: list[DashboardBffApp] = []
    seen_binds: list[tuple[str, int]] = []

    class _DummyServer:
        def serve_forever(self) -> None:
            return None

    def _fake_serve(app: DashboardBffApp, host: str = "127.0.0.1", port: int = 0) -> _DummyServer:
        seen_apps.append(app)
        seen_binds.append((host, port))
        return _DummyServer()

    monkeypatch.setattr(bff_mod, "serve_bff", _fake_serve)
    assert pg_backend._serve_dashboard_cli("127.0.0.1", 8081) == 0
    assert (
        pg_backend._serve_dashboard_cli(
            "127.0.0.1", 8081, auto_provision_session=True, cookie_secure=False
        )
        == 0
    )
    assert [(app.auto_provision_session, app.cookie_secure) for app in seen_apps] == [
        (False, True),
        (True, False),
    ]
    assert seen_binds == [("127.0.0.1", 8081), ("127.0.0.1", 8081)]


def test_live_lab_cli_and_compose_dashboard_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import apps.dashboard_bff.server as bff_mod

    monkeypatch.delenv("UAD_DASHBOARD_ALLOW_INSECURE_COOKIE", raising=False)
    seen: list[tuple[bool, bool, str, int]] = []

    class _DummyServer:
        def serve_forever(self) -> None:
            return None

    def _fake_serve(app: DashboardBffApp, host: str = "127.0.0.1", port: int = 0) -> _DummyServer:
        seen.append((app.auto_provision_session, app.cookie_secure, host, port))
        return _DummyServer()

    monkeypatch.setattr(bff_mod, "serve_bff", _fake_serve)
    assert live_lab._main_cli(["serve-dashboard"]) == 0
    assert (
        live_lab._main_cli(
            ["serve-dashboard", "--auto-provision-session", "--allow-insecure-http-cookie"]
        )
        == 0
    )
    assert seen == [
        (False, True, "127.0.0.1", 8080),
        (True, False, "127.0.0.1", 8080),
    ]

    compose_text = (ROOT / "deploy" / "compose" / "alpha-live-lab" / "compose.yaml").read_text(
        encoding="utf-8"
    )
    assert "--auto-provision-session" in compose_text
    assert "--allow-insecure-http-cookie" in compose_text
