"""Client for the Felicity Solar Fsolar cloud API (app 4.x protocol).

Since the December 2026 server upgrade the API expects the Fsolar mobile
app protocol: ``/app/...`` paths, app headers (``source``, ``version``,
``Node``, ``lang``) and the app version in the login payload. Accounts
moved to the European site are refused on the international host and must
log in on ``shine-api-eu.felicitysolar.com`` with ``Node: EU``; the client
switches automatically when the server says so. Responses keep the JSON
envelope ``{"code": 200, "message": ..., "data": ...}``. Login
RSA-encrypts the password with a public key that is shipped inside the web
app bundle, and returns a bearer token that is sent back verbatim in the
``Authorization`` header (the ``Bearer_`` prefix is part of the token value).
"""

from __future__ import annotations

import base64
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from aiohttp import ClientError, ClientSession
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_der_public_key

_LOGGER = logging.getLogger(__name__)

API_BASE_INT = "https://shine-api.felicitysolar.com"
API_BASE_EU = "https://shine-api-eu.felicitysolar.com"
# Fsolar app version presented to the server; keep near the current release.
APP_VERSION = "4.1.13"

# Taken from the Shine web app (assets/index.*.js, jsencrypt setPublicKey).
_LOGIN_PUBLIC_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAnAJE68pjWZmtSg6ZJs9FZugJXC6bBSlu"
    "TW6mJttOLOaljrdErVnM5DNN+YFzpB9pAysTErjY1bnSVuEwQSwptnqUji7Ch2qMj2n+0eCp8p6v"
    "tSh7/tFr2ul8nDRtkoswLANAIwtUk/G85ipMpmY1W642LImnEJmGkkddlbjbjxJTZWR5hc/d9cPW"
    "b+AR77LxFFrMik3c+44v1kQlIPFP6EjIbOvt/Lv7fHWD9JI/YzN4y1gK7C/VQdNGuikQyNg+5W3r"
    "g9ecYf9I5uLAQwY/hxeI3lbNsErebqKe2EbJ8AwcNIC0lDBz53Sq0ML89QapEuy3fB+upuctxLUL"
    "VDCbNwIDAQAB"
)

CODE_OK = 200
CODE_TOKEN_EXPIRED = 998
CODE_UNKNOWN_ACCOUNT = 1002005
CODE_MOVED_TO_EU = 1006062
# 1002006 wrong password, 2001528 insufficient rights.
_AUTH_CODES = {CODE_TOKEN_EXPIRED, CODE_UNKNOWN_ACCOUNT, 1002006, 2001528}

_TZ_RE = re.compile(r"UTC([+-])(\d{1,2}):?(\d{2})?")


class FelicitySolarError(Exception):
    """Generic API failure."""

    def __init__(self, message: str, code: int | None = None) -> None:
        """Keep the server's error code next to the message."""
        super().__init__(message)
        self.code = code


class FelicitySolarAuthError(FelicitySolarError):
    """Credentials or token rejected."""


def parse_tz_offset(value: str | None) -> timedelta:
    """Turn a device time zone such as ``UTC+02:00`` into an offset."""
    match = _TZ_RE.fullmatch((value or "").strip())
    if not match:
        return timedelta()
    sign, hours, minutes = match.groups()
    offset = timedelta(hours=int(hours), minutes=int(minutes or 0))
    return -offset if sign == "-" else offset


def encrypt_password(password: str) -> str:
    """RSA-encrypt a password the same way the web portal does."""
    key = load_der_public_key(base64.b64decode(_LOGIN_PUBLIC_KEY))
    return base64.b64encode(key.encrypt(password.encode(), padding.PKCS1v15())).decode()


def _is_eu_redirect(err: FelicitySolarError) -> bool:
    """True when the international node refuses an account moved to the
    European site (or demands a newer app, which for migrated accounts
    is the same refusal)."""
    text = str(err).lower()
    return (
        err.code == CODE_MOVED_TO_EU
        or "european site" in text
        or "update your app" in text
    )


class FelicitySolarApi:
    """Minimal async client covering login, device list and snapshots."""

    def __init__(self, session: ClientSession, username: str, password: str) -> None:
        """Store credentials; no network access happens here."""
        self._session = session
        self._username = username
        self._password = password
        self._token: str | None = None
        self._api_base = API_BASE_INT
        self._node = "INT"

    async def async_login(self) -> None:
        """Exchange credentials for a token, switching to the EU node if
        the account was moved to the European site."""
        try:
            data = await self._login_once()
        except FelicitySolarError as err:
            if self._node == "EU" or not _is_eu_redirect(err):
                raise
            _LOGGER.debug("Account moved to the European site, retrying on EU node")
            self._api_base = API_BASE_EU
            self._node = "EU"
            try:
                data = await self._login_once()
            except Exception as eu_err:
                self._api_base = API_BASE_INT
                self._node = "INT"
                # Not an EU account, so the refusal really was about the app version.
                if getattr(eu_err, "code", None) == CODE_UNKNOWN_ACCOUNT:
                    raise err from eu_err
                raise
        token = data.get("token")
        if not token:
            raise FelicitySolarAuthError("Login response contained no token")
        self._token = token

    async def _login_once(self) -> dict[str, Any]:
        return await self._post(
            "/app/base/userlogin",
            {
                "userName": self._username,
                "password": encrypt_password(self._password),
                "version": APP_VERSION,
            },
            auth=False,
        )

    async def async_get_devices(self) -> list[dict[str, Any]]:
        """Return every device visible to the account."""
        data = await self._post(
            "/app/device/list_device_all_type", {"pageNum": 1, "pageSize": 100}
        )
        return data.get("dataList") or []

    async def async_get_snapshot(
        self, device_sn: str, device_type: str, tz_offset: timedelta
    ) -> dict[str, Any]:
        """Return the latest sample for a device.

        ``dateStr`` must be the current time in the device's own time zone; the
        server answers with the most recent sample at or before it.
        """
        local_now = datetime.now(timezone.utc).astimezone(timezone(tz_offset))
        return await self._post(
            "/app/device/get_device_snapshot",
            {
                "deviceSn": device_sn,
                "deviceType": device_type,
                "dateStr": local_now.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

    async def _post(
        self, path: str, payload: dict[str, Any], *, auth: bool = True, retry: bool = True
    ) -> dict[str, Any]:
        """POST a JSON envelope, re-logging in once if the token expired
        or the account was moved to the European site."""
        if auth and self._token is None:
            await self.async_login()

        headers = {
            "lang": "en_US",
            "source": "ANDROID",
            "version": APP_VERSION,
            "Node": self._node,
        }
        if auth and self._token:
            headers["Authorization"] = self._token

        try:
            response = await self._session.post(
                f"{self._api_base}{path}", json=payload, headers=headers
            )
            response.raise_for_status()
            body = await response.json(content_type=None)
        except ClientError as err:
            raise FelicitySolarError(f"Request to {path} failed: {err}") from err

        code = body.get("code")
        if code == CODE_OK:
            return body.get("data") or {}

        message = body.get("message") or f"code {code}"
        if code in _AUTH_CODES:
            error = FelicitySolarAuthError(message, code)
        else:
            error = FelicitySolarError(f"{path}: {message}", code)
        moved = self._node == "INT" and _is_eu_redirect(error)
        if (code == CODE_TOKEN_EXPIRED or moved) and auth and retry:
            self._token = None
            await self.async_login()
            return await self._post(path, payload, auth=auth, retry=False)
        raise error
