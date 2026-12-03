"""Client for SRP's My Account hourly usage API.

This module has no Home Assistant imports so it can be tested (and later
published as a library) on its own. It is synchronous, built on ``requests``,
and must be called from an executor thread inside Home Assistant.

The request flow mirrors the ``srpenergy`` library (login, fetch an XSRF
cookie, then read ``usage/hourlydetail``). It exists in-tree because the
per-bucket time-of-use data is not exposed by the released library.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
import re
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser
import requests

BASE_URL = "https://myaccount.srpnet.com/myaccountapi/api/"
LOGIN_OK_MESSAGE = "Log in successful."
ACCOUNT_ID_RE = re.compile(r"^\d{9}$")
PHOENIX = ZoneInfo("America/Phoenix")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": BASE_URL,
}

_TOU_KEYS = {
    "on_peak": ("onPeakKwh", "onPeakCost"),
    "off_peak": ("offPeakKwh", "offPeakCost"),
    "shoulder": ("shoulderKwh", "shoulderCost"),
    "super_off_peak": ("superOffPeakKwh", "superOffPeakCost"),
}


class SrpError(Exception):
    """Base error for the SRP client."""


class SrpConnectionError(SrpError):
    """SRP could not be reached."""


class SrpAuthError(SrpError):
    """SRP rejected the credentials."""


@dataclass(frozen=True, slots=True)
class UsageRow:
    """One hour of usage. ``start`` is timezone-aware (UTC)."""

    start: datetime
    kwh: dict[str, float]
    cost: dict[str, float]


def is_valid_account_id(account_id: str) -> bool:
    """Return True if the account id looks like SRP's 9-digit format."""
    return bool(ACCOUNT_ID_RE.match(account_id))


def parse_row(raw: dict[str, Any]) -> UsageRow:
    """Convert one raw ``hourlyUsageList`` entry into a UsageRow."""
    start = date_parser.parse(raw["date"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=PHOENIX)
    start = start.astimezone(UTC)

    kwh = {b: float(raw[k]) for b, (k, _) in _TOU_KEYS.items()}
    cost = {b: float(raw[c]) for b, (_, c) in _TOU_KEYS.items()}

    # Non-TOU plans report only the totals; TOU/EZ-3 plans may report a zero
    # total with the buckets filled in. Always make total consistent.
    total_kwh = float(raw["totalKwh"]) or sum(kwh.values())
    total_cost = float(raw["totalCost"]) or sum(cost.values())
    kwh["total"] = total_kwh
    cost["total"] = total_cost
    return UsageRow(start=start, kwh=kwh, cost=cost)


class SrpUsageClient:
    """Fetch hourly usage from SRP."""

    def __init__(
        self, account_id: str, username: str, password: str, timeout: int = 30
    ) -> None:
        """Initialize the client."""
        self._account_id = account_id
        self._username = username
        self._password = password
        self._timeout = timeout

    def validate(self) -> None:
        """Log in, raising SrpAuthError/SrpConnectionError/SrpError on failure."""
        with requests.Session() as session:
            session.headers.update(BROWSER_HEADERS)
            self._login(session)

    def get_usage(self, start: date, end: date) -> list[UsageRow]:
        """Return hourly rows for the inclusive local date range, oldest first."""
        with requests.Session() as session:
            session.headers.update(BROWSER_HEADERS)
            self._login(session)
            try:
                response = session.get(
                    BASE_URL + "login/antiforgerytoken", timeout=self._timeout
                )
                token = response.cookies.get("xsrf-token")
                if token is None:
                    raise SrpError("XSRF token cookie missing")
                response = session.get(
                    BASE_URL + "usage/hourlydetail",
                    params={
                        "billaccount": self._account_id,
                        "beginDate": start.strftime("%m-%d-%Y"),
                        "endDate": end.strftime("%m-%d-%Y"),
                    },
                    headers={"x-xsrf-token": unquote(token)},
                    timeout=self._timeout,
                )
                self._check(response, "usage/hourlydetail")
                payload = response.json()
                rows = [parse_row(raw) for raw in payload["hourlyUsageList"]]
            except requests.exceptions.ConnectionError as err:
                raise SrpConnectionError(str(err)) from err
            except requests.exceptions.Timeout as err:
                raise SrpConnectionError(str(err)) from err
            except (requests.exceptions.RequestException, ValueError, KeyError) as err:
                raise SrpError(f"Unexpected response from SRP: {err}") from err
        return sorted(rows, key=lambda row: row.start)

    def _login(self, session: requests.Session) -> None:
        try:
            response = session.post(
                BASE_URL + "login/authorize",
                data={"username": self._username, "password": self._password},
                timeout=self._timeout,
            )
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as err:
            raise SrpConnectionError(str(err)) from err
        except requests.exceptions.RequestException as err:
            raise SrpError(str(err)) from err

        if response.status_code in (400, 401):
            raise SrpAuthError("Credentials rejected")
        self._check(response, "login/authorize")
        try:
            message = response.json().get("message")
        except (ValueError, AttributeError) as err:
            raise SrpError("Login response was not JSON") from err
        if message != LOGIN_OK_MESSAGE:
            raise SrpAuthError(f"Login failed: {message}")

    @staticmethod
    def _check(response: requests.Response, step: str) -> None:
        if response.status_code == 403:
            # Cloudflare / SRP access control, not a credentials problem.
            raise SrpError(f"Access denied (403) during {step}; SRP may be blocking")
        if not response.ok:
            raise SrpError(f"HTTP {response.status_code} during {step}")
