# SRP Usage for Home Assistant

Imports hourly electricity usage and cost from your [SRP](https://myaccount.srpnet.com)
(Salt River Project) account into Home Assistant's long-term statistics, **split by
time-of-use bucket**: on-peak, off-peak, shoulder and super off-peak, plus the total.

Home Assistant's built-in *SRP Energy* integration only imports the combined total.
This one uses a different domain (`srp_usage`), so the two can run side by side.

## Install

**HACS:** add `https://github.com/cdiaz2799/srp-hass-integration` as a custom repository
(category *Integration*), install **SRP Usage**, and restart.

**Manual:** copy `custom_components/srp_usage/` into your Home Assistant
`config/custom_components/` folder and restart.

Then go to **Settings → Devices & services → Add integration → SRP Usage**.

You need your 9-digit SRP account ID and the login you use at myaccount.srpnet.com.
The first run backfills the number of days you choose (default 90); later runs only
fetch the last few days, re-importing the previous 48 hours because SRP revises recent hours.

## What you get

**Statistics** (Settings → Developer tools → Statistics, search `srp_usage`). Ten series,
one energy (kWh) and one cost (USD) for each of `total`, `on_peak`, `off_peak`, `shoulder`
and `super_off_peak`, named like `srp_usage:<account>_on_peak_energy`.

**Sensors** (device "SRP \<account\>"): yesterday's energy and cost per bucket
(total, on-peak and off-peak energy and total cost are enabled by default; the rest are
opt-in), and a diagnostic "Latest data" timestamp.

## Energy dashboard

Statistics are not entities, so pick them by name in **Settings → Dashboards → Energy**:

- Flat or non-TOU plan: add `…_total_energy` as grid consumption, with "Use an entity
  tracking the total costs" set to `…_total_cost`.
- TOU plan: add one grid consumption source per bucket (`on_peak`, `off_peak`, ...) and
  select the matching `…_cost` series for each. Do not also add `total`, or usage is counted twice.

## Things to know

- SRP data lags by up to a day; today's hours usually appear tomorrow. Polling is every 3 hours.
- Arizona has no daylight saving time, so SRP timestamps are interpreted as `America/Phoenix`.
- SRP has no public API. This logs in the way the website does and could break, or be blocked
  by SRP, without notice. A blocked login shows as an "unexpected response" error.
- Removing the integration does not delete its statistics.

## Development

```bash
uv venv --python 3.14 && uv pip install -r requirements_test.txt
.venv/bin/python -m pytest --cov=custom_components.srp_usage
```

Before publishing, replace
`brand/icon.png`.
