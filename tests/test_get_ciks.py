"""Tests for the company list step: the download of the SEC ticker list."""
import pandas as pd
import pytest

import get_ciks


class FakeResponse:
    """A reply from the SEC site."""

    def __init__(self, status_code, payload=None):
        """Sets the status and the body of the reply."""
        self.status_code = status_code
        self.text = "body"
        self._payload = payload

    def json(self):
        """Gives the body as parsed data."""
        return self._payload


TICKERS = {
    "0": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
    "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty work directory with the SEC contact set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SEC_USER_AGENT", "test-agent test@example.com")
    return tmp_path


def test_makes_output_directory_and_writes_ciks(workdir, monkeypatch):
    calls = []

    def fake_get(url, headers=None, **kwargs):
        """Records the headers and gives the ticker list."""
        calls.append(headers)
        return FakeResponse(200, TICKERS)

    monkeypatch.setattr(get_ciks.requests, "get", fake_get)

    get_ciks.main()

    result = pd.read_csv(workdir / "sec_data" / "ciks.csv", dtype={"cik": str})
    assert list(result.columns) == ["cik", "ticker", "company_name"]
    assert result["cik"].tolist() == ["0000789019", "0000320193"]
    assert calls[0]["User-Agent"] == "test-agent test@example.com"


def test_http_error_exits_non_zero(workdir, monkeypatch):
    monkeypatch.setattr(get_ciks.requests, "get", lambda url, **kwargs: FakeResponse(403))

    with pytest.raises(SystemExit) as exit_info:
        get_ciks.main()

    assert exit_info.value.code not in (0, None)
    assert not (workdir / "sec_data" / "ciks.csv").exists()


def test_request_has_a_timeout(workdir, monkeypatch):
    seen = {}

    def fake_get(url, headers=None, **kwargs):
        """Records the request options and gives the ticker list."""
        seen.update(kwargs)
        return FakeResponse(200, TICKERS)

    monkeypatch.setattr(get_ciks.requests, "get", fake_get)

    get_ciks.main()

    assert seen.get("timeout") == 30
