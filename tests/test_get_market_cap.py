"""Tests for the market cap step: the market cap of each ticker from Finnhub."""
import pandas as pd
import pytest

import get_market_cap


class FakeFinnhub:
    """A Finnhub client that gives one fixed market cap in millions of USD."""

    def __init__(self, api_key=None):
        """Accepts the API key and does nothing."""
        pass

    def company_basic_financials(self, symbol, metric):
        """Gives the fixed market cap for each ticker."""
        return {"metric": {"marketCapitalization": 2.5}}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty work directory with a fake Finnhub client and no waits."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FINNHUB_API_KEY", "test-key")
    monkeypatch.setattr(get_market_cap.finnhub, "Client", FakeFinnhub)
    monkeypatch.setattr(get_market_cap.time, "sleep", lambda seconds: None)
    return tmp_path


def write_ciks(workdir):
    """Writes a ticker list with two companies."""
    (workdir / "sec_data").mkdir(exist_ok=True)
    (workdir / "sec_data" / "ciks.csv").write_text(
        "cik,ticker,company_name\n0000000001,AAA,A CORP\n0000000002,BBB,B CORP\n"
    )


def test_writes_header_when_output_file_does_not_exist(workdir):
    write_ciks(workdir)

    get_market_cap.main()

    result = pd.read_csv(workdir / "sec_data" / "market_cap_data.csv", dtype={"cik": str})
    assert list(result.columns) == ["cik", "ticker", "market_cap"]
    assert result["ticker"].tolist() == ["AAA", "BBB"]
    assert result["cik"].tolist() == ["0000000001", "0000000002"]
    assert result["market_cap"].tolist() == [2500000.0, 2500000.0]


def test_clears_rows_of_previous_run(workdir):
    write_ciks(workdir)
    (workdir / "sec_data" / "market_cap_data.csv").write_text(
        "cik,ticker,market_cap\n0000000009,OLD,1.0\n"
    )

    get_market_cap.main()

    result = pd.read_csv(workdir / "sec_data" / "market_cap_data.csv")
    assert result["ticker"].tolist() == ["AAA", "BBB"]


def test_missing_ciks_file_exits_non_zero(workdir):
    with pytest.raises(SystemExit) as exit_info:
        get_market_cap.main()

    assert exit_info.value.code not in (0, None)


class ApiError(Exception):
    """An error from the Finnhub client."""
    pass


def scripted_client(script, calls, default=2.5):
    """Builds a Finnhub client that gives the planned results for each ticker."""

    class Client:
        """A Finnhub client that follows the plan."""

        def __init__(self, api_key=None):
            """Accepts the API key and does nothing."""
            pass

        def company_basic_financials(self, symbol, metric):
            """Records the ticker, then gives or raises its next result."""
            calls.append(symbol)
            outcomes = script.get(symbol)
            outcome = outcomes.pop(0) if outcomes else default
            if isinstance(outcome, Exception):
                raise outcome
            return {"metric": {"marketCapitalization": outcome}}

    return Client


def write_many_ciks(workdir, tickers):
    """Writes a ticker list with one company for each ticker."""
    (workdir / "sec_data").mkdir(exist_ok=True)
    lines = ["cik,ticker,company_name"]
    lines += [f"{number:010d},{ticker},{ticker} CORP" for number, ticker in enumerate(tickers, start=1)]
    (workdir / "sec_data" / "ciks.csv").write_text("\n".join(lines) + "\n")


def read_output(workdir):
    """Reads the market cap file that the step writes."""
    return pd.read_csv(workdir / "sec_data" / "market_cap_data.csv",
                       dtype={"cik": str, "ticker": str}, keep_default_na=False, na_values={"market_cap": [""]})


TEN = ["T0", "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9"]


def test_one_failed_ticker_does_not_lose_the_batch(workdir, monkeypatch):
    write_many_ciks(workdir, TEN)
    calls = []
    script = {"T3": [ApiError("FinnhubAPIException(status_code: 500): server error")] * 20, "T5": [None] * 20}
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client(script, calls))

    get_market_cap.main()

    result = read_output(workdir)
    assert result["ticker"].tolist() == TEN
    caps = dict(zip(result["ticker"], result["market_cap"]))
    assert pd.isna(caps["T3"]) and pd.isna(caps["T5"])
    assert [caps[t] for t in TEN if t not in ("T3", "T5")] == [2500000.0] * 8
    assert calls == TEN
    errors = (workdir / "error.txt").read_text()
    assert "T3" in errors and "T5" in errors


def test_429_waits_and_tries_the_ticker_again(workdir, monkeypatch):
    write_many_ciks(workdir, ["AAA", "BBB"])
    calls, sleeps = [], []
    script = {"AAA": [ApiError("FinnhubAPIException(status_code: 429): API limit reached"), 4.0]}
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client(script, calls))
    monkeypatch.setattr(get_market_cap.time, "sleep", sleeps.append)

    get_market_cap.main()

    result = read_output(workdir)
    assert result["market_cap"].tolist() == [4000000.0, 2500000.0]
    assert calls == ["AAA", "AAA", "BBB"]
    assert get_market_cap.RATE_LIMIT_WAIT_SECONDS in sleeps


def test_429_retry_count_has_a_bound(workdir, monkeypatch):
    write_many_ciks(workdir, ["AAA", "BBB", "CCC"])
    calls = []
    script = {"AAA": [ApiError("status_code: 429")] * 100}
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client(script, calls))

    get_market_cap.main()

    result = read_output(workdir)
    assert pd.isna(result["market_cap"].iloc[0])
    assert result["market_cap"].tolist()[1:] == [2500000.0, 2500000.0]
    assert calls.count("AAA") == get_market_cap.MAX_RATE_LIMIT_RETRIES + 1


def test_exits_non_zero_when_most_tickers_have_no_value(workdir, monkeypatch):
    write_many_ciks(workdir, TEN)
    calls = []
    script = {ticker: [ApiError("status_code: 500")] * 20 for ticker in TEN[:6]}
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client(script, calls))

    with pytest.raises(SystemExit) as exit_info:
        get_market_cap.main()

    assert exit_info.value.code not in (0, None)
    assert read_output(workdir)["ticker"].tolist() == TEN


def test_error_log_does_not_hold_the_api_key(workdir, monkeypatch):
    write_many_ciks(workdir, ["AAA", "BBB", "CCC"])
    script = {"AAA": [ApiError("GET /stock/metric?symbol=AAA&token=test-key failed")]}
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client(script, []))

    get_market_cap.main()

    assert "test-key" not in (workdir / "error.txt").read_text()


def test_ticker_named_na_keeps_its_name(workdir, monkeypatch):
    write_many_ciks(workdir, ["NA", "BBB"])
    calls = []
    monkeypatch.setattr(get_market_cap.finnhub, "Client", scripted_client({}, calls))

    get_market_cap.main()

    assert calls == ["NA", "BBB"]
    assert read_output(workdir)["ticker"].tolist() == ["NA", "BBB"]


def test_tickers_argument_limits_the_requests_to_the_listed_tickers(workdir):
    write_ciks(workdir)
    (workdir / "sec_data" / "prescreen_tickers.csv").write_text("cik,ticker\n0000000002,BBB\n")
    calls = []

    class CountingFinnhub(FakeFinnhub):
        """A Finnhub client that records each ticker."""

        def company_basic_financials(self, symbol, metric):
            """Records the ticker and gives the fixed market cap."""
            calls.append(symbol)
            return super().company_basic_financials(symbol, metric)

    get_market_cap.finnhub.Client = CountingFinnhub

    get_market_cap.main(["--tickers", "sec_data/prescreen_tickers.csv"])

    assert calls == ["BBB"]
    result = pd.read_csv(workdir / "sec_data" / "market_cap_data.csv", dtype={"cik": str})
    assert result["ticker"].tolist() == ["BBB"]
    assert result["cik"].tolist() == ["0000000002"]


def test_empty_ticker_list_writes_the_header_only_and_passes(workdir):
    (workdir / "sec_data").mkdir()
    (workdir / "sec_data" / "prescreen_tickers.csv").write_text("cik,ticker\n")

    get_market_cap.main(["--tickers", "sec_data/prescreen_tickers.csv"])

    result = pd.read_csv(workdir / "sec_data" / "market_cap_data.csv")
    assert list(result.columns) == ["cik", "ticker", "market_cap"]
    assert len(result) == 0


def test_missing_ticker_list_exits_non_zero(workdir):
    write_ciks(workdir)

    with pytest.raises(SystemExit) as exit_info:
        get_market_cap.main(["--tickers", "sec_data/prescreen_tickers.csv"])

    assert exit_info.value.code not in (0, None)
