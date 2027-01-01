"""Tests for the screen step: the screen of the fundamentals file."""
import pandas as pd
import pytest

import screener

RATIO_COLUMNS = [
    "operating_cash_flow_over_total_assets_last_10years",
    "market_cap_over_operating_cash_flow_last_10years",
    "net_cash_for_investments_over_operating_cash_flow_last_10years",
    "debt_service_over_operating_cash_flow_last_10years",
    "market_cap_to_sales_last_10years",
]
PASS = ["[0.5, 0.2]", "[50, 10]", "[-0.5, 0.0]", "[0.9, 0.1]", "[30, 5]"]
FAIL = ["[0.5, 0.01]", "[50, 10]", "[-0.5, 0.0]", "[0.9, 0.1]", "[30, 5]"]


def write_fundamentals(workdir, rows):
    """Writes a fundamentals file with the given tickers and ratios."""
    (workdir / "sec_data").mkdir(exist_ok=True)
    frame = pd.DataFrame(
        [[cik, ticker, *ratios] for cik, ticker, ratios in rows],
        columns=["cik", "ticker", *RATIO_COLUMNS],
    )
    frame.to_csv(workdir / "sec_data" / "fundamentals.csv", index=False)


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty work directory."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_makes_output_directory_and_writes_one_file_per_match(workdir):
    write_fundamentals(workdir, [(1, "AAA", PASS), (2, "BBB", FAIL)])

    screener.main()

    result = pd.read_csv(workdir / "sec_data" / "screen_results.csv")
    assert result["ticker"].tolist() == ["AAA"]
    per_ticker = workdir / "sec_data" / "screened_company_fundamentals"
    assert [path.name for path in per_ticker.iterdir()] == ["AAA.csv"]


def test_no_match_writes_header_only_result(workdir):
    write_fundamentals(workdir, [(2, "BBB", FAIL)])

    screener.main()

    result = pd.read_csv(workdir / "sec_data" / "screen_results.csv")
    assert len(result) == 0
    assert "ticker" in result.columns
    assert "cik" in result.columns


def test_missing_fundamentals_file_exits_non_zero(workdir):
    with pytest.raises(SystemExit) as exit_info:
        screener.main()

    assert exit_info.value.code not in (0, None)


def per_ticker_names(workdir):
    """Lists the names of the per-ticker output files."""
    return sorted(path.name for path in (workdir / "sec_data" / "screened_company_fundamentals").iterdir())


def read_results(workdir):
    """Reads the result file of the screener."""
    return pd.read_csv(workdir / "sec_data" / "screen_results.csv", dtype={"ticker": str}, keep_default_na=False)


def test_undefined_older_ratio_does_not_reject_a_valid_last_value(workdir):
    with_none = ["[0.5, 0.2]", "[None, 10]", "[-0.5, 0.0]", "[None, 0.1]", "[30, 5]"]
    with_nan = ["[0.5, 0.2]", "[nan, 10]", "[-0.5, 0.0]", "[nan, 0.1]", "[30, 5]"]
    write_fundamentals(workdir, [(1, "AAA", with_none), (2, "BBB", with_nan)])

    screener.main()

    assert read_results(workdir)["ticker"].tolist() == ["AAA", "BBB"]


def test_undefined_last_ratio_rejects_the_ticker(workdir):
    last_none = ["[0.5, 0.2]", "[10, None]", "[-0.5, 0.0]", "[0.9, 0.1]", "[30, 5]"]
    last_nan = ["[0.5, 0.2]", "[10, nan]", "[-0.5, 0.0]", "[0.9, 0.1]", "[30, 5]"]
    empty_cell = ["[0.5, 0.2]", "", "[-0.5, 0.0]", "[0.9, 0.1]", "[30, 5]"]
    write_fundamentals(workdir, [(1, "AAA", last_none), (2, "BBB", last_nan), (3, "CCC", empty_cell), (4, "DDD", PASS)])

    screener.main()

    assert read_results(workdir)["ticker"].tolist() == ["DDD"]


def test_ticker_named_na_keeps_its_name(workdir):
    write_fundamentals(workdir, [(1, "NA", PASS)])

    screener.main()

    assert read_results(workdir)["ticker"].tolist() == ["NA"]
    assert per_ticker_names(workdir) == ["NA.csv"]


def test_ticker_with_path_characters_writes_no_file(workdir):
    write_fundamentals(workdir, [(1, "../../escape", PASS), (2, "BRK.B", PASS), (3, "BF-B", PASS)])

    screener.main()

    assert not (workdir.parent / "escape.csv").exists()
    assert not list(workdir.parent.glob("escape*"))
    assert per_ticker_names(workdir) == ["BF-B.csv", "BRK.B.csv"]
    assert read_results(workdir)["ticker"].tolist() == ["BRK.B", "BF-B"]
    assert "escape" in (workdir / "error.txt").read_text()


def test_removes_the_per_ticker_files_of_the_previous_run(workdir):
    old_dir = workdir / "sec_data" / "screened_company_fundamentals"
    old_dir.mkdir(parents=True)
    (old_dir / "OLD.csv").write_text("cik,ticker\n9,OLD\n")
    (old_dir / "notes.md").write_text("keep\n")
    write_fundamentals(workdir, [(1, "AAA", PASS)])

    screener.main()

    assert per_ticker_names(workdir) == ["AAA.csv", "notes.md"]


def test_each_limit_of_the_screen(workdir):
    at_limit = ["[0.15]", "[10]", "[-0.3]", "[0.1]", "[10]"]
    outside = {"LOWA": (0, "[0.149]"), "HIGHB": (1, "[10.1]"), "LOWC": (2, "[-0.31]"), "HIGHC": (2, "[0.01]"),
               "HIGHD": (3, "[0.11]"), "HIGHE": (4, "[10.1]")}
    rows = [(1, "EDGE", at_limit), (2, "ZERO", ["[0.15]", "[10]", "[0.0]", "[0.1]", "[10]"])]
    for number, (ticker, (index, cell)) in enumerate(outside.items(), start=3):
        ratios = list(at_limit)
        ratios[index] = cell
        rows.append((number, ticker, ratios))
    write_fundamentals(workdir, rows)

    screener.main()

    result = pd.read_csv(workdir / "sec_data" / "screen_results.csv")
    assert result["ticker"].tolist() == ["EDGE", "ZERO"]


def test_prescreen_keeps_each_ticker_that_passes_the_tests_that_need_no_market_cap(workdir):
    write_fundamentals(workdir, [
        (1, "NOCAP", ["[0.2]", "", "[-0.1]", "[0.05]", ""]),
        (2, "PRICEY", ["[0.2]", "[99]", "[-0.1]", "[0.05]", "[99]"]),
        (3, "LOWRETURN", ["[0.1]", "[5]", "[-0.1]", "[0.05]", "[5]"]),
        (4, "SPENDER", ["[0.2]", "[5]", "[-0.5]", "[0.05]", "[5]"]),
        (5, "DEBTOR", ["[0.2]", "[5]", "[-0.1]", "[0.5]", "[5]"]),
    ])

    screener.main(["--prescreen"])

    result = pd.read_csv(workdir / "sec_data" / "prescreen_tickers.csv", dtype=str)
    assert list(result.columns) == ["cik", "ticker"]
    assert result["ticker"].tolist() == ["NOCAP", "PRICEY"]


def test_prescreen_does_not_write_the_screen_result(workdir):
    write_fundamentals(workdir, [(1, "AAA", PASS)])

    screener.main(["--prescreen"])

    assert not (workdir / "sec_data" / "screen_results.csv").exists()
    assert not (workdir / "sec_data" / "screened_company_fundamentals").exists()


def test_full_screen_gives_the_same_matches_as_before_the_prescreen(workdir):
    write_fundamentals(workdir, [(1, "AAA", PASS), (2, "PRICEY", ["[0.2]", "[99]", "[-0.1]", "[0.05]", "[5]"])])

    screener.main(["--prescreen"])
    screener.main()

    result = pd.read_csv(workdir / "sec_data" / "screen_results.csv")
    assert result["ticker"].tolist() == ["AAA"]
