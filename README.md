# Felicity Solar for Home Assistant

Home Assistant integration for Felicity Solar battery storage and inverters,
reading live data from the Shine cloud (`shine-api.felicitysolar.com`) — the same
backend the Shine app and web portal use.

## Features

- Config flow login with the Shine account e-mail and password (RSA-encrypted the
  same way the portal does it), automatic token refresh, and a re-auth prompt when
  the password changes.
- One Home Assistant device per device on the account, discovered automatically.
- Sensors created only for values a device actually reports, so a battery pack does
  not get a wall of empty inverter entities. New values are picked up while running
  (for example PV strings that only report during the day).
- Polls every 5 minutes by default, matching the 300 s upload interval of the
  hardware. Change it under the integration's **Configure** button (1–60 minutes);
  the entry reloads with the new interval right away.

### Sensors

`battSoc` (Battery, `device_class: battery`) plus state of health, battery power,
voltage, current, stored energy, capacity, min/max cell voltage and temperature,
WiFi signal, status, and — on inverters — PV/load/grid power, output voltage and
frequency, and the daily/total energy counters.

Per-cell diagnostics are exposed too: `cellVolt1`…`cellVolt16` in mV and
`cellTemp1`…`cellTemp8` in °C. Cells and temperature channels the pack does not
have are skipped (a channel reporting the 3276.7 sentinel counts as unused).

## Installation (HACS)

1. HACS → three-dot menu → **Custom repositories**.
2. Add this repository URL, category **Integration**.
3. Install **Felicity Solar**, then restart Home Assistant.
4. Settings → Devices & Services → **Add Integration** → *Felicity Solar*, and sign in.

Manual install: copy `custom_components/felicity_solar` into your
`config/custom_components/` directory and restart.

## API notes

Reverse-engineered from the Fsolar app; there is no public API contract, so
Felicity can change it without warning. Since the December 2026 server
upgrade the client speaks the app 4.x protocol (`/app/...` paths, app
headers including the regional `Node` header) and switches accounts moved
to the European site to `shine-api-eu.felicitysolar.com` automatically.

| Call | Purpose |
| --- | --- |
| `POST /app/base/userlogin` | `{userName, password: RSA_PKCS1v15(pw), version: <app version>}` → `data.token` |
| `POST /app/device/list_device_all_type` | `{pageNum, pageSize}` → devices on the account |
| `POST /app/device/get_device_snapshot` | `{deviceSn, deviceType, dateStr}` → latest sample |

The token is sent verbatim in the `Authorization` header (it already carries its
`Bearer_` prefix). `dateStr` must be the current time in the device's own time
zone, formatted `YYYY-MM-DD HH:MM:SS`; response code `998` means the token expired
and the client logs in again.

## Development

```bash
python3 tests/test_api.py
```
