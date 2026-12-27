"""Request reading in the runtime API: bad Content-Length, stalled bodies, deep JSON."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import threading
import time
import uuid

import pytest

_BFF_TESTS = Path(__file__).resolve().parent / "test_runtime_http_oidc_dashboard_bff.py"
_spec = importlib.util.spec_from_file_location("_runtime_http_fixture", _BFF_TESTS)
fx_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx_mod)

from services.ingest.http.observations import observations_endpoint as obs_http  # noqa: E402
from services.runtime import http_server  # noqa: E402
from services.runtime.http_server import ApiHttpHandler, ApiRuntimeApp, serve_api  # noqa: E402
from services.runtime.oidc_jwks import sign_jwt  # noqa: E402

NOW = fx_mod.NOW
TENANT_A = fx_mod.TENANT_A
DEVICE_A = fx_mod.DEVICE_A
REQ_ID = fx_mod.REQ_ID
CONSENTS = f"/api/v1/tenants/{TENANT_A}/consents"
DEPTH_BOUND = 64


@pytest.fixture(scope="module")
def runtime():
    fx = fx_mod._make_runtime_fixture()
    app = ApiRuntimeApp(verifier=fx["verifier"], policy_engine=fx["policy_engine"], clock=lambda: NOW)
    user = sign_jwt(fx_mod._user_claims(TENANT_A), private_key=fx["es_priv"], kid="kid-es-active")
    collector = sign_jwt(fx_mod._collector_claims(TENANT_A), private_key=fx["rs_priv"], kid="kid-rs-active")
    return {"fx": fx, "app": app, "user": user, "collector": collector}


def _fresh_app(runtime) -> ApiRuntimeApp:
    fx = runtime["fx"]
    return ApiRuntimeApp(verifier=fx["verifier"], policy_engine=fx["policy_engine"], clock=lambda: NOW)


def _headers(token: str) -> dict[str, str]:
    return {"X-Request-Id": REQ_ID, "Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _nested(depth: int) -> str:
    return "[" * depth + "]" * depth


def _observation(**changes):
    v2 = json.loads((fx_mod.ROOT / "tests/fixtures/planning/e02/envelope.json").read_text())
    obs = dict(v2["cases"][0]["envelope"])
    obs.update(tenant_id=TENANT_A, device_id=DEVICE_A, source_record_id=f"src-{uuid.uuid4()}",
               observation_id=str(uuid.uuid4()))
    obs["idempotency_key"] = obs_http.envelope_v2.idempotency_key(TENANT_A, obs["source_id"], obs["source_record_id"])
    obs.update(changes)
    return obs


class _Server:
    def __init__(self, app: ApiRuntimeApp, **kwargs) -> None:
        self.httpd = serve_api(app, **kwargs)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def raw(self, request: bytes, *, wait: float = 10.0) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=wait) as sock:
            sock.sendall(request)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    return b"".join(chunks)
                chunks.append(chunk)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _status_and_body(reply: bytes) -> tuple[int, bytes]:
    head, _, body = reply.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


# 1. Content-Length that is not a number

@pytest.mark.parametrize("value", [b"abc", b"-5", b"1e3", b"0x10"])
def test_bad_content_length_answers_400_problem(runtime, value: bytes) -> None:
    server = _Server(runtime["app"])
    try:
        reply = server.raw(
            b"POST " + CONSENTS.encode() + b" HTTP/1.1\r\nHost: x\r\nX-Request-Id: " + REQ_ID.encode()
            + b"\r\nContent-Length: " + value + b"\r\n\r\n"
        )
    finally:
        server.close()
    status, body = _status_and_body(reply)
    assert status == 400
    doc = json.loads(body)
    assert doc["code"] == "UAD_REQ_INVALID_FORMAT"
    assert doc["request_id"] == REQ_ID


# 2. A body shorter than Content-Length must not hold a thread forever

def test_handler_has_a_finite_default_timeout() -> None:
    assert ApiHttpHandler.timeout == http_server.DEFAULT_REQUEST_TIMEOUT_SECONDS
    assert 0 < ApiHttpHandler.timeout <= 120


def test_short_body_is_disconnected_after_the_request_timeout(runtime) -> None:
    server = _Server(runtime["app"], request_timeout=0.5)
    try:
        started = time.monotonic()
        reply = server.raw(
            b"POST " + CONSENTS.encode() + b" HTTP/1.1\r\nHost: x\r\nContent-Length: 50\r\n\r\nab", wait=10.0
        )
        elapsed = time.monotonic() - started
        assert reply == b""
        assert elapsed < 5.0
        ok = server.raw(b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
        assert _status_and_body(ok)[0] == 200
    finally:
        server.close()


def test_request_timeout_comes_from_the_environment(runtime, monkeypatch) -> None:
    monkeypatch.setenv("UAD_API_REQUEST_TIMEOUT_SECONDS", "7.5")
    httpd = serve_api(runtime["app"])
    try:
        assert httpd.RequestHandlerClass.timeout == 7.5
    finally:
        httpd.server_close()
    for bad in ("0", "-1", "nan", "inf", "soon", "1e10"):
        monkeypatch.setenv("UAD_API_REQUEST_TIMEOUT_SECONDS", bad)
        with pytest.raises(ValueError):
            serve_api(runtime["app"])
    for bad in (0, 1e10, 10**400, "30"):
        with pytest.raises(ValueError, match="request_timeout must be"):
            serve_api(runtime["app"], request_timeout=bad)


# 3. Deeply nested JSON

def _exhaust_the_decoder(monkeypatch, body: bytes) -> None:
    """Make the decoder give up on ``body``. How deep it can really read depends on the Python version."""
    loads = json.loads

    def limited(text, *args, **kwargs):
        if text in (body, body.decode()):
            raise RecursionError("maximum recursion depth exceeded")
        return loads(text, *args, **kwargs)

    monkeypatch.setattr(json, "loads", limited)


def test_private_route_too_deep_for_the_parser_answers_400(runtime, monkeypatch) -> None:
    body = ('{"purpose":' + _nested(100_000) + "}").encode()
    _exhaust_the_decoder(monkeypatch, body)
    res = runtime["app"].dispatch("POST", CONSENTS, headers=_headers(runtime["user"]), body=body)
    assert res.status == 400
    assert res.json()["code"] == "UAD_REQ_INVALID_FORMAT"


def test_private_route_deeper_than_the_bound_answers_400(runtime) -> None:
    app = _fresh_app(runtime)
    deep = ('{"purpose":"passive_discovery","note":' + _nested(DEPTH_BOUND) + "}").encode()
    res = app.dispatch("POST", CONSENTS, headers=_headers(runtime["user"]), body=deep)
    assert res.status == 400
    assert res.json()["code"] == "UAD_REQ_INVALID_FORMAT"
    shallow = ('{"purpose":"passive_discovery","note":' + _nested(DEPTH_BOUND - 1) + "}").encode()
    res_ok = app.dispatch("POST", CONSENTS, headers=_headers(runtime["user"]), body=shallow)
    assert res_ok.status == 201, res_ok.body


def test_observation_batch_too_deep_for_the_parser_answers_400(runtime, monkeypatch) -> None:
    body = (
        '{"batch_version":"1.0.0","batch_id":"' + str(uuid.uuid4()) + '","observations":['
        + _nested(100_000) + "]}"
    ).encode()
    _exhaust_the_decoder(monkeypatch, body)
    res = _fresh_app(runtime).dispatch(
        "POST", obs_http.ROUTE, headers=_headers(runtime["collector"]), body=body
    )
    assert res.status == 400
    assert res.json()["code"] == "UAD_REQ_INVALID_FORMAT"


def test_whitespace_padded_content_length_is_accepted_consistently(runtime) -> None:
    import email.message
    import io

    app = _fresh_app(runtime)
    sink = http_server.InMemoryObservationSink()
    app.observations_endpoint.sink = sink
    obs = _observation()
    payload = json.dumps(
        {"batch_version": "1.0.0", "batch_id": str(uuid.uuid4()), "observations": [obs]}
    ).encode("utf-8")

    # Exercise ApiHttpHandler._handle end-to-end without requiring a live socket.
    handler = ApiHttpHandler.__new__(ApiHttpHandler)
    handler.app = app
    handler.path = obs_http.ROUTE
    headers = email.message.Message()
    headers["Host"] = "x"
    headers["X-Request-Id"] = REQ_ID
    headers["Authorization"] = f"Bearer {runtime['collector']}"
    headers["Content-Type"] = "application/json"
    headers["Content-Length"] = f" {len(payload)} "
    handler.headers = headers
    handler.rfile = io.BytesIO(payload)
    handler.wfile = io.BytesIO()
    sent_status: list[int] = []
    handler.send_response = lambda code, *_args: sent_status.append(code)  # type: ignore[method-assign]
    handler.send_header = lambda *_args: None  # type: ignore[method-assign]
    handler.end_headers = lambda: None  # type: ignore[method-assign]
    handler._handle("POST")
    assert sent_status == [202]
    assert json.loads(handler.wfile.getvalue())["receipt"]["counts"] == {
        "accepted": 1, "conflict": 0, "duplicate": 0, "rejected": 0
    }

    ep_res = app.observations_endpoint.handle(
        "POST",
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runtime['collector']}",
            "Content-Length": f" {len(payload)} ",
        },
        payload,
    )
    assert ep_res.status == 202


@pytest.mark.parametrize(
    ("padding", "allowed"),
    [(" ", True), ("\t", True), *((char, False) for char in "\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0")],
)
def test_only_space_and_tab_may_pad_content_length(runtime, padding: str, allowed: bool) -> None:
    app = _fresh_app(runtime)
    server = _Server(app)
    try:
        for template in ("{pad}{n}", "{n}{pad}"):
            payload = json.dumps(
                {"batch_version": "1.0.0", "batch_id": str(uuid.uuid4()), "observations": [_observation()]}
            ).encode()
            headers = _headers(runtime["collector"])
            headers["Content-Length"] = template.format(pad=padding, n=len(payload))
            lines = "".join(f"{name}: {value}\r\n" for name, value in headers.items())
            reply = server.raw(f"POST {obs_http.ROUTE} HTTP/1.1\r\nHost: x\r\n{lines}\r\n".encode("latin-1") + payload)
            assert _status_and_body(reply)[0] == (202 if allowed else 400)
            direct = app.observations_endpoint.handle("POST", headers, payload)
            assert direct.status == (202 if allowed else 413)
    finally:
        server.close()
    assert app.observations_endpoint.sink.count() == (2 if allowed else 0)


@pytest.mark.parametrize("depth", [DEPTH_BOUND, 2_000])
def test_deep_raw_value_is_rejected_per_record(runtime, depth: int) -> None:
    app = _fresh_app(runtime)
    sink = http_server.InMemoryObservationSink()
    app.observations_endpoint.sink = sink
    good = _observation()
    deep_obs = _observation(raw_value="__DEEP__")
    text = json.dumps({"batch_version": "1.0.0", "batch_id": str(uuid.uuid4()),
                       "observations": [good, deep_obs]})
    body = text.replace('"__DEEP__"', _nested(depth)).encode()
    res = app.dispatch("POST", obs_http.ROUTE, headers=_headers(runtime["collector"]), body=body)
    assert res.status == 202, res.body
    doc = res.json()
    assert doc["receipt"]["counts"] == {"accepted": 1, "conflict": 0, "duplicate": 0, "rejected": 1}
    assert doc["records"][0]["status"] == "accepted"
    assert doc["records"][0]["collector_observation_id"] == good["observation_id"]
    assert doc["records"][1]["status"] == "rejected"
    assert doc["records"][1]["collector_observation_id"] == deep_obs["observation_id"]
    assert doc["records"][1]["errors"] == ["nesting_too_deep"]
    assert sink.count() == 1


def test_endpoint_refuses_unparsable_depth_as_malformed_batch(runtime, monkeypatch) -> None:
    endpoint = _fresh_app(runtime).observations_endpoint
    body = (
        '{"batch_version":"1.0.0","batch_id":"' + str(uuid.uuid4()) + '","observations":['
        + _nested(100_000) + "]}"
    ).encode()
    _exhaust_the_decoder(monkeypatch, body)
    res = endpoint.handle(
        "POST",
        {"Content-Type": "application/json", "Authorization": f"Bearer {runtime['collector']}"},
        body,
    )
    assert res.status == 400
    assert res.body["error"]["code"] == "malformed_batch"


def test_exceeds_json_depth_counts_lists_and_objects() -> None:
    assert not obs_http.exceeds_json_depth({"a": [1, {"b": []}]}, limit=4)
    assert obs_http.exceeds_json_depth({"a": [1, {"b": [[]]}]}, limit=4)
    assert not obs_http.exceeds_json_depth("text", limit=0)
    assert obs_http.exceeds_json_depth(json.loads(_nested(5_000)))


@pytest.mark.parametrize("header_value", ["1" * 5_000, "0" * 4_999 + "1"])
def test_overlong_content_length_answers_400_and_closes_connection(runtime, header_value: str) -> None:
    server = _Server(runtime["app"])
    try:
        reply = server.raw(
            f"POST {CONSENTS} HTTP/1.1\r\nHost: x\r\nX-Request-Id: {REQ_ID}\r\nContent-Length: {header_value}\r\n\r\n".encode()
        )
    finally:
        server.close()
    status, body = _status_and_body(reply)
    assert status == 400
    doc = json.loads(body)
    assert doc["code"] == "UAD_REQ_INVALID_FORMAT"
    assert doc["request_id"] == REQ_ID


@pytest.mark.parametrize("header_value", ["1" * 5_000, "0" * 4_999 + "1"])
def test_endpoint_rejects_overlong_content_length_as_batch_too_large(runtime, header_value: str) -> None:
    endpoint = _fresh_app(runtime).observations_endpoint
    res = endpoint.handle(
        "POST",
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runtime['collector']}",
            "Content-Length": header_value,
        },
        b"{}",
    )
    assert res.status == 413
    assert res.body["error"]["code"] == "batch_too_large"


# 4. Duplicate Content-Length, Transfer-Encoding, bool timeout, correlation ID sanitization


@pytest.mark.parametrize(
    "header_lines",
    [
        [("Content-Length", "{n}"), ("Content-Length", "abc")],
        [("Content-Length", "abc"), ("Content-Length", "{n}")],
        [("Content-Length", "{n}"), ("content-length", "99999999")],
        [("CONTENT-LENGTH", "99999999"), ("Content-Length", "{n}")],
        [("Content-Length", "{n}"), ("Content-Length", "{n_plus}")],
        [("Content-Length", "{n}"), ("Content-Length", "{n}")],
        [("Content-Length", ""), ("Content-Length", "{n}")],
        [("Content-Length", "{n}"), ("Content-Length", "")],
        [("Content-Length", "")],
    ],
)
def test_duplicate_or_empty_content_length_rejected_on_observations_and_private_routes(
    runtime, header_lines: list[tuple[str, str]]
) -> None:
    app = _fresh_app(runtime)
    sink = http_server.InMemoryObservationSink()
    app.observations_endpoint.sink = sink
    obs = _observation()
    batch_body = json.dumps(
        {"batch_version": "1.0.0", "batch_id": str(uuid.uuid4()), "observations": [obs]}
    ).encode("utf-8")
    private_body = b'{"purpose":"passive_discovery"}'

    server = _Server(app)
    try:
        for path, token, body in (
            (obs_http.ROUTE, runtime["collector"], batch_body),
            (CONSENTS, runtime["user"], private_body),
        ):
            n = len(body)
            rendered = "".join(
                f"{name}: {val.format(n=n, n_plus=n + 10)}\r\n" for name, val in header_lines
            )
            raw_req = (
                f"POST {path} HTTP/1.1\r\n"
                f"Host: x\r\n"
                f"X-Request-Id: {REQ_ID}\r\n"
                f"Authorization: Bearer {token}\r\n"
                f"Content-Type: application/json\r\n"
                f"{rendered}\r\n"
            ).encode("utf-8") + body
            reply = server.raw(raw_req)
            status, resp_body = _status_and_body(reply)
            assert status == 400
            doc = json.loads(resp_body)
            assert doc["code"] == "UAD_REQ_INVALID_FORMAT"
            assert doc["request_id"] == REQ_ID
    finally:
        server.close()
    assert sink.count() == 0


@pytest.mark.parametrize("with_cl", [False, True])
def test_transfer_encoding_rejected_400_and_closes_connection(runtime, with_cl: bool) -> None:
    app = _fresh_app(runtime)
    sink = http_server.InMemoryObservationSink()
    app.observations_endpoint.sink = sink
    obs = _observation()
    payload = json.dumps(
        {"batch_version": "1.0.0", "batch_id": str(uuid.uuid4()), "observations": [obs]}
    ).encode("utf-8")
    chunked = f"{len(payload):x}\r\n".encode("ascii") + payload + b"\r\n0\r\n\r\n"
    cl_header = f"Content-Length: {len(chunked)}\r\n" if with_cl else ""

    server = _Server(app)
    try:
        raw_req = (
            f"POST {obs_http.ROUTE} HTTP/1.1\r\n"
            f"Host: x\r\n"
            f"X-Request-Id: {REQ_ID}\r\n"
            f"Authorization: Bearer {runtime['collector']}\r\n"
            f"Content-Type: application/json\r\n"
            f"{cl_header}"
            f"Transfer-Encoding: chunked\r\n\r\n"
        ).encode("utf-8") + chunked
        reply = server.raw(raw_req)
    finally:
        server.close()
    status, resp_body = _status_and_body(reply)
    assert status == 400
    assert json.loads(resp_body)["code"] == "UAD_REQ_INVALID_FORMAT"
    assert sink.count() == 0


def test_serve_api_rejects_bool_request_timeout(runtime) -> None:
    for val in (True, False):
        with pytest.raises(ValueError):
            serve_api(runtime["app"], request_timeout=val)  # type: ignore[arg-type]


def test_invalid_framing_drops_invalid_correlation_id_and_preserves_valid(runtime) -> None:
    bad = runtime["app"].invalid_framing(
        {"X-Request-Id": REQ_ID, "X-Correlation-Id": "bad correlation id with spaces!"}
    )
    assert bad.status == 400
    assert "X-Correlation-Id" not in bad.headers

    good = runtime["app"].invalid_framing(
        {"X-Request-Id": REQ_ID, "X-Correlation-Id": "corr-abc-123"}
    )
    assert good.status == 400
    assert good.headers["X-Correlation-Id"] == "corr-abc-123"
