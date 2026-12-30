"""Self-check for the API client. Run with: python tests/test_api.py"""

import asyncio
import base64
import importlib.util
import sys
import types
from datetime import timedelta
from pathlib import Path

# aiohttp is only used for typing and one except clause; stub it so the check
# runs without a Home Assistant environment installed.
if "aiohttp" not in sys.modules:
    _stub = types.ModuleType("aiohttp")
    _stub.ClientError = type("ClientError", (Exception,), {})
    _stub.ClientSession = object
    sys.modules["aiohttp"] = _stub

# Loaded by path: the package __init__ imports Home Assistant, api.py does not.
_spec = importlib.util.spec_from_file_location(
    "felicity_api",
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "felicity_solar"
    / "api.py",
)
_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_api)

FelicitySolarApi = _api.FelicitySolarApi
FelicitySolarAuthError = _api.FelicitySolarAuthError
FelicitySolarError = _api.FelicitySolarError
encrypt_password = _api.encrypt_password
parse_tz_offset = _api.parse_tz_offset


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    async def json(self, content_type=None):
        return self._body


class FakeSession:
    """Replays a queued list of response envelopes and records the requests."""

    def __init__(self, bodies):
        self._bodies = list(bodies)
        self.calls = []

    async def post(self, url, json, headers):
        self.calls.append((url, json, headers))
        return FakeResponse(self._bodies.pop(0))


def test_tz_offset():
    assert parse_tz_offset("UTC+02:00") == timedelta(hours=2)
    assert parse_tz_offset("UTC-05:30") == timedelta(hours=-5, minutes=-30)
    assert parse_tz_offset(None) == timedelta()
    assert parse_tz_offset("garbage") == timedelta()


def test_encrypt_password():
    first = encrypt_password("hunter2")
    second = encrypt_password("hunter2")
    assert len(base64.b64decode(first)) == 256  # 2048-bit RSA block
    assert first != second  # PKCS#1 v1.5 padding is randomised


def test_login_and_auth_header():
    session = FakeSession([{"code": 200, "message": "ok", "data": {"token": "Bearer_x"}}])
    api = FelicitySolarApi(session, "user@example.com", "pw")
    asyncio.run(api.async_login())
    _url, payload, headers = session.calls[0]
    assert payload["userName"] == "user@example.com"
    assert payload["password"] != "pw"
    assert payload["version"] == _api.APP_VERSION
    assert "Authorization" not in headers
    assert headers["source"] == "ANDROID"
    assert headers["version"] == _api.APP_VERSION
    assert headers["Node"] == "INT"
    assert _url.endswith("/app/base/userlogin")


def test_snapshot_relogins_on_expired_token():
    session = FakeSession(
        [
            {"code": 200, "data": {"token": "Bearer_old"}},
            {"code": 998, "message": "expired"},
            {"code": 200, "data": {"token": "Bearer_new"}},
            {"code": 200, "data": {"battSoc": "21"}},
        ]
    )
    api = FelicitySolarApi(session, "user@example.com", "pw")
    data = asyncio.run(api.async_get_snapshot("SN1", "BP", timedelta(hours=2)))
    assert data == {"battSoc": "21"}
    assert session.calls[-1][2]["Authorization"] == "Bearer_new"
    date_str = session.calls[-1][1]["dateStr"]
    assert len(date_str) == 19 and date_str[4] == "-" and date_str[13] == ":"


def test_wrong_password_raises_auth_error():
    session = FakeSession([{"code": 1002006, "message": "Wrong password"}])
    api = FelicitySolarApi(session, "user@example.com", "pw")
    try:
        asyncio.run(api.async_login())
    except FelicitySolarAuthError:
        return
    raise AssertionError("expected FelicitySolarAuthError")



def test_login_switches_to_eu_node():
    session = FakeSession(
        [
            {
                "code": 1006062,
                "message": "Due to an upgrade of the Fsolar server, you have "
                "been granted access to exclusive European site services",
            },
            {"code": 200, "data": {"token": "Bearer_eu"}},
            {"code": 200, "data": {"dataList": [{"deviceSn": "SN1"}]}},
        ]
    )
    api = FelicitySolarApi(session, "user@example.com", "pw")
    devices = asyncio.run(api.async_get_devices())
    assert devices == [{"deviceSn": "SN1"}]
    assert session.calls[0][0].startswith("https://shine-api.felicitysolar.com/")
    assert session.calls[1][0].startswith("https://shine-api-eu.felicitysolar.com/")
    assert session.calls[1][2]["Node"] == "EU"
    # Data calls stay on the EU node with the EU token.
    assert session.calls[2][0].startswith("https://shine-api-eu.felicitysolar.com/")
    assert session.calls[2][0].endswith("/app/device/list_device_all_type")
    assert session.calls[2][2]["Authorization"] == "Bearer_eu"


def test_outdated_app_is_not_reported_as_bad_credentials():
    refusals = [
        {"code": 1, "message": "Please update your app"},
        {"code": 1002005, "message": "Account does not exist"},
    ]
    session = FakeSession(refusals * 2)
    api = FelicitySolarApi(session, "user@example.com", "pw")
    for _ in range(2):
        try:
            asyncio.run(api.async_login())
        except FelicitySolarError as err:
            assert not isinstance(err, FelicitySolarAuthError)
            assert "update your app" in str(err)
        else:
            raise AssertionError("expected FelicitySolarError")
    # The failed switch is undone: the second login starts on INT again.
    assert session.calls[2][0].startswith("https://shine-api.felicitysolar.com/")
    assert session.calls[2][2]["Node"] == "INT"


def test_wrong_password_on_eu_node_raises_auth_error():
    session = FakeSession(
        [
            {"code": 1006062, "message": "moved"},
            {"code": 1002006, "message": "Wrong password"},
        ]
    )
    api = FelicitySolarApi(session, "user@example.com", "pw")
    try:
        asyncio.run(api.async_login())
    except FelicitySolarAuthError:
        return
    raise AssertionError("expected FelicitySolarAuthError")


def test_data_call_switches_to_eu_node():
    moved = {"code": 1006062, "message": "moved"}
    session = FakeSession(
        [
            {"code": 200, "data": {"token": "Bearer_int"}},
            moved,
            moved,
            {"code": 200, "data": {"token": "Bearer_eu"}},
            {"code": 200, "data": {"dataList": [{"deviceSn": "SN1"}]}},
        ]
    )
    api = FelicitySolarApi(session, "user@example.com", "pw")
    assert asyncio.run(api.async_get_devices()) == [{"deviceSn": "SN1"}]
    url, _payload, headers = session.calls[-1]
    assert url.startswith("https://shine-api-eu.felicitysolar.com/")
    assert headers["Node"] == "EU"
    assert headers["Authorization"] == "Bearer_eu"


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_"):
            func()
            print(f"ok {name}")
