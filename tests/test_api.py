"""Client parsing and HTTP behaviour (no network)."""

from datetime import UTC, date, datetime
from unittest.mock import MagicMock, patch

import pytest
import requests

from custom_components.srp_usage.api import (
    SrpAuthError,
    SrpConnectionError,
    SrpError,
    SrpUsageClient,
    is_valid_account_id,
    parse_row,
)

RAW = {
    "date": "2026-06-01T14:00:00",
    "totalKwh": 0,
    "totalCost": 0,
    "onPeakKwh": 1.0,
    "offPeakKwh": 2.0,
    "shoulderKwh": 0.0,
    "superOffPeakKwh": 0.5,
    "onPeakCost": 0.2,
    "offPeakCost": 0.1,
    "shoulderCost": 0.0,
    "superOffPeakCost": 0.02,
}


def test_account_id_validation() -> None:
    assert is_valid_account_id("123456789")
    assert not is_valid_account_id("12345678")
    assert not is_valid_account_id("12345678a")


def test_parse_row_naive_is_phoenix_and_total_falls_back() -> None:
    row = parse_row(RAW)
    assert row.start == datetime(2026, 6, 1, 21, tzinfo=UTC)
    assert row.kwh["total"] == 3.5
    assert row.cost["total"] == pytest.approx(0.32)
    assert row.kwh["super_off_peak"] == 0.5


def test_parse_row_offset_and_explicit_total() -> None:
    row = parse_row({**RAW, "date": "2026-06-01T14:00:00-7:00", "totalKwh": 9.0})
    assert row.start == datetime(2026, 6, 1, 21, tzinfo=UTC)
    assert row.kwh["total"] == 9.0


def _response(status=200, payload=None, cookies=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.ok = status < 400
    resp.json.return_value = payload
    resp.cookies = cookies or {}
    return resp


def _session(post=None, get=None) -> MagicMock:
    session = MagicMock()
    session.__enter__.return_value = session
    session.post.side_effect = post
    session.get.side_effect = get
    session.headers = {}
    return session


def _client() -> SrpUsageClient:
    return SrpUsageClient("123456789", "u", "p")


def test_validate_ok() -> None:
    session = _session(post=[_response(payload={"message": "Log in successful."})])
    with patch("requests.Session", return_value=session):
        _client().validate()


@pytest.mark.parametrize(
    ("post", "exc"),
    [
        ([_response(401)], SrpAuthError),
        ([_response(200, {"message": "Bad password"})], SrpAuthError),
        ([_response(403)], SrpError),
        ([_response(500)], SrpError),
        ([requests.exceptions.ConnectionError("x")], SrpConnectionError),
        ([requests.exceptions.Timeout("x")], SrpConnectionError),
        ([requests.exceptions.InvalidURL("x")], SrpError),
    ],
)
def test_validate_failures(post, exc) -> None:
    session = _session(post=post)
    with patch("requests.Session", return_value=session), pytest.raises(exc) as info:
        _client().validate()
    if exc is SrpError:
        assert not isinstance(info.value, (SrpAuthError, SrpConnectionError))


def test_validate_non_json_login() -> None:
    resp = _response(200)
    resp.json.side_effect = ValueError
    with patch("requests.Session", return_value=_session(post=[resp])), pytest.raises(
        SrpError
    ):
        _client().validate()


def test_get_usage_sorted_and_params() -> None:
    login = _response(payload={"message": "Log in successful."})
    token = _response(cookies={"xsrf-token": "a%3Db"})
    later = {**RAW, "date": "2026-06-01T15:00:00"}
    data = _response(payload={"hourlyUsageList": [later, RAW]})
    session = _session(post=[login], get=[token, data])
    with patch("requests.Session", return_value=session):
        rows = _client().get_usage(date(2026, 6, 1), date(2026, 6, 2))
    assert [r.start.hour for r in rows] == [21, 22]
    kwargs = session.get.call_args_list[1].kwargs
    assert kwargs["params"] == {
        "billaccount": "123456789",
        "beginDate": "06-01-2026",
        "endDate": "06-02-2026",
    }
    assert kwargs["headers"] == {"x-xsrf-token": "a=b"}


@pytest.mark.parametrize(
    ("get", "exc"),
    [
        ([_response(cookies={})], SrpError),
        ([_response(cookies={"xsrf-token": "t"}), _response(500)], SrpError),
        ([_response(cookies={"xsrf-token": "t"}), _response(200, {"oops": 1})], SrpError),
        ([requests.exceptions.ConnectionError("x")], SrpConnectionError),
        ([requests.exceptions.Timeout("x")], SrpConnectionError),
    ],
)
def test_get_usage_failures(get, exc) -> None:
    login = _response(payload={"message": "Log in successful."})
    session = _session(post=[login], get=get)
    with patch("requests.Session", return_value=session), pytest.raises(exc):
        _client().get_usage(date(2026, 6, 1), date(2026, 6, 2))
