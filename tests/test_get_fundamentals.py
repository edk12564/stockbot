"""Tests for the fundamentals step: the fundamentals file from cached SEC data and market caps."""
import ast
import csv
import shutil
import socket
from pathlib import Path

import pytest

import get_fundamentals

REPO_ROOT = Path(__file__).resolve().parents[1]
COLUMN_MAPPINGS = REPO_ROOT / "edgar_column_mappings.json"
DERIVATIVE_MAPPINGS = REPO_ROOT / "fundamentals_derivative_mapping.json"

EXPECTED_HEADER = [
    "cik", "ticker", "operating_cash_flow_last_10years", "free_cash_flow_last_10years",
    "net_cash_for_investments_over_operating_cash_flow_last_10years",
    "debt_service_over_operating_cash_flow_last_10years",
    "current_assets_last_10years", "total_debt_last_10years",
    "operating_cash_flow_over_total_assets_last_10years",
    "market_cap_to_sales_last_10years", "assets_last_10years",
    "net_cash_for_investments_last_10years", "debt_service_last_10years",
    "net_cash_for_financing_last_10years", "liabilities_last_10years",
    "sales_last_10years", "shares_outstanding",
    "market_cap_over_operating_cash_flow_last_10years", "market_cap",
]

CACHE_HEADER = [
    "cik", "current_assets_last_10years", "net_cash_for_investments_last_10years",
    "assets_last_10years", "debt_service_last_10years", "sales_last_10years",
    "operating_cash_flow_last_10years", "net_cash_for_financing_last_10years",
    "liabilities_last_10years", "shares_outstanding",
]

CIKS = [
    ("0000000101", "AAA", "Triple A Corp"),
    ("0001652044", "GOOGL", "Alphabet Inc."),
    ("0000000202", "EMPTY", "Empty Cells Inc"),
    ("0000000303", "NOMC", "No Market Cap Inc"),
    ("0000000404", "ZERO", "Zero Cash Flow Inc"),
    ("0000000999", "NOCACHE", "Not In Cache ETF"),
    ("0000000505", "BBB", "Triple B Corp"),
    ("0000000606", "CCC", "Triple C Corp"),
    ("0000000707", "NA", "Ticker Named NA Corp"),
    ("0001652044", "GOOG", "Alphabet Inc."),
]

CACHE = [
    (101, "[300, 350]", "[-50, -20]", "[1000, 1000]", "[10, 20]", "[400, 500]", "[100, 200]", "[-5, -6]", "[600, 650]", "[10, 10]"),
    (1652044, "[7, 8]", "[-30, -60]", "[500, 600]", "[3, 6]", "[100, 200]", "[60, 120]", "[-1, -2]", "[200, 250]", "[12, 12]"),
    (202, "", "[-1, -2]", "[50, 60]", "", "", "", "", "[20, 30]", ""),
    (303, "[1, 2]", "[-4, -8]", "[80, 160]", "[2, 4]", "[10, 20]", "[8, 16]", "[0, 0]", "[5, 5]", "[1, 1]"),
    (404, "[1, 2]", "[-5, -5]", "[100, 100]", "[1, 1]", "[10, 20]", "[0, 50]", "[0, 0]", "[5, 5]", "[1, 1]"),
    (505, "[1]", "[-1]", "[10]", "[1]", "[5]", "[2]", "[0]", "[5]", "[1]"),
    (606, "[1]", "[-1]", "[10]", "[1]", "[5]", "[2]", "[0]", "[5]", "[1]"),
    (707, "[1]", "[-1]", "[10]", "[1]", "[5]", "[2]", "[0]", "[5]", "[1]"),
    (808, "[1]", "[-1]", "[10]", "[1]", "[5]", "[2]", "[0]", "[5]", "[1]"),
]

MARKET_CAPS = [
    ("0000000101", "AAA", "4000.0"),
    ("0001652044", "GOOGL", "2400.0"),
    ("0000000202", "EMPTY", "900.0"),
    ("0000000404", "ZERO", "1000.0"),
    ("0000000999", "NOCACHE", "777.0"),
    ("0000000505", "BBB", "10.0"),
    ("0000000606", "CCC", "10.0"),
    ("0000000707", "NA", "10.0"),
    ("0001652044", "GOOG", "2400.0"),
]


def write_csv(path, header, rows):
    """Writes a CSV file with a header and rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Blocks every network connection."""
    def refuse(*args, **kwargs):
        """Fails the test on a network connection."""
        raise AssertionError("the fundamentals step must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse)


@pytest.fixture
def paths(tmp_path):
    """Builds the input files in a temp directory and gives their paths."""
    sec = tmp_path / "sec_data"
    write_csv(sec / "ciks.csv", ["cik", "ticker", "company_name"], CIKS)
    write_csv(sec / "companyfacts_cache.csv", CACHE_HEADER, CACHE)
    write_csv(sec / "market_cap_data.csv", ["cik", "ticker", "market_cap"], MARKET_CAPS)
    return {
        "ciks_path": sec / "ciks.csv",
        "cache_path": sec / "companyfacts_cache.csv",
        "market_cap_path": sec / "market_cap_data.csv",
        "output_path": sec / "fundamentals.csv",
        "column_mappings_path": COLUMN_MAPPINGS,
        "derivative_mappings_path": DERIVATIVE_MAPPINGS,
        "error_path": tmp_path / "error.txt",
    }


def read_raw(path):
    """Reads a CSV file as a list of rows."""
    with open(path, newline="") as f:
        return list(csv.reader(f))


def read_rows(path):
    """Reads a CSV file as one record for each ticker."""
    with open(path, newline="") as f:
        return {row["ticker"]: row for row in csv.DictReader(f)}


def cell(row, column):
    """Parses one list cell of a row."""
    return ast.literal_eval(row[column])


def test_writes_the_header_of_the_current_fundamentals_file(paths):
    get_fundamentals.build_fundamentals(**paths)

    assert read_raw(paths["output_path"])[0] == EXPECTED_HEADER


def test_writes_one_row_for_each_ticker_in_the_order_of_the_cik_file(paths):
    get_fundamentals.build_fundamentals(**paths)

    raw = read_raw(paths["output_path"])
    assert [row[1] for row in raw[1:]] == [ticker for _, ticker, _ in CIKS]
    assert {len(row) for row in raw} == {len(EXPECTED_HEADER)}


def test_copies_the_raw_values_of_the_cik_from_the_cache(paths):
    get_fundamentals.build_fundamentals(**paths)

    aaa = read_rows(paths["output_path"])["AAA"]
    assert aaa["cik"] == "101"
    assert aaa["current_assets_last_10years"] == "[300, 350]"
    assert aaa["net_cash_for_investments_last_10years"] == "[-50, -20]"
    assert aaa["assets_last_10years"] == "[1000, 1000]"
    assert aaa["debt_service_last_10years"] == "[10, 20]"
    assert aaa["sales_last_10years"] == "[400, 500]"
    assert aaa["operating_cash_flow_last_10years"] == "[100, 200]"
    assert aaa["net_cash_for_financing_last_10years"] == "[-5, -6]"
    assert aaa["liabilities_last_10years"] == "[600, 650]"
    assert aaa["shares_outstanding"] == "[10, 10]"
    assert aaa["free_cash_flow_last_10years"] == ""
    assert aaa["total_debt_last_10years"] == ""


def test_adds_the_market_cap_of_the_cik(paths):
    get_fundamentals.build_fundamentals(**paths)

    rows = read_rows(paths["output_path"])
    assert rows["AAA"]["market_cap"] == "4000.0"
    assert rows["NOMC"]["market_cap"] == ""


def test_calculates_the_five_ratio_columns(paths):
    get_fundamentals.build_fundamentals(**paths)

    aaa = read_rows(paths["output_path"])["AAA"]
    assert cell(aaa, "operating_cash_flow_over_total_assets_last_10years") == [0.1, 0.2]
    assert cell(aaa, "net_cash_for_investments_over_operating_cash_flow_last_10years") == [-0.5, -0.1]
    assert cell(aaa, "debt_service_over_operating_cash_flow_last_10years") == [0.1, 0.1]
    assert cell(aaa, "market_cap_to_sales_last_10years") == [10.0, 8.0]
    assert cell(aaa, "market_cap_over_operating_cash_flow_last_10years") == [40.0, 20.0]


def test_tickers_that_share_a_cik_get_the_same_values(paths):
    get_fundamentals.build_fundamentals(**paths)

    rows = read_rows(paths["output_path"])
    goog, googl = rows["GOOG"], rows["GOOGL"]
    assert goog["operating_cash_flow_last_10years"] == "[60, 120]"
    assert cell(goog, "market_cap_over_operating_cash_flow_last_10years") == [40.0, 20.0]
    assert goog["market_cap"] == "2400.0"
    for column in EXPECTED_HEADER:
        if column != "ticker":
            assert goog[column] == googl[column], column


def test_cik_that_is_not_in_the_cache_gets_a_row_with_no_sec_values(paths):
    get_fundamentals.build_fundamentals(**paths)

    row = read_rows(paths["output_path"])["NOCACHE"]
    assert row["cik"] == "999"
    assert row["market_cap"] == "777.0"
    for column in EXPECTED_HEADER:
        if column not in ("cik", "ticker", "market_cap"):
            assert row[column] == "", column


def test_empty_cache_cells_stay_empty_and_their_ratios_stay_empty(paths):
    get_fundamentals.build_fundamentals(**paths)

    row = read_rows(paths["output_path"])["EMPTY"]
    assert row["assets_last_10years"] == "[50, 60]"
    assert row["net_cash_for_investments_last_10years"] == "[-1, -2]"
    assert row["operating_cash_flow_last_10years"] == ""
    assert row["sales_last_10years"] == ""
    assert row["operating_cash_flow_over_total_assets_last_10years"] == ""
    assert row["net_cash_for_investments_over_operating_cash_flow_last_10years"] == ""
    assert row["debt_service_over_operating_cash_flow_last_10years"] == ""
    assert row["market_cap_to_sales_last_10years"] == ""
    assert row["market_cap_over_operating_cash_flow_last_10years"] == ""


def test_ticker_with_no_market_cap_gets_no_market_cap_ratio(paths):
    get_fundamentals.build_fundamentals(**paths)

    row = read_rows(paths["output_path"])["NOMC"]
    assert row["market_cap_to_sales_last_10years"] == ""
    assert row["market_cap_over_operating_cash_flow_last_10years"] == ""
    assert cell(row, "operating_cash_flow_over_total_assets_last_10years") == [0.1, 0.1]


def test_zero_denominator_gives_none_for_that_year_only(paths):
    get_fundamentals.build_fundamentals(**paths)

    row = read_rows(paths["output_path"])["ZERO"]
    assert cell(row, "market_cap_over_operating_cash_flow_last_10years") == [None, 20.0]
    assert cell(row, "debt_service_over_operating_cash_flow_last_10years") == [None, 0.02]
    assert cell(row, "operating_cash_flow_over_total_assets_last_10years") == [0.0, 0.5]


def test_ticker_named_na_keeps_its_name(paths):
    get_fundamentals.build_fundamentals(**paths)

    assert read_rows(paths["output_path"])["NA"]["cik"] == "707"


def test_stops_with_a_clear_message_when_the_cache_file_does_not_exist(paths):
    paths["cache_path"].unlink()
    paths["output_path"].write_text("old content\n")

    with pytest.raises(SystemExit) as stop:
        get_fundamentals.build_fundamentals(**paths)

    assert "companyfacts_cache.csv" in str(stop.value)
    assert paths["output_path"].read_text() == "old content\n"


def test_stops_when_the_cache_file_lacks_a_mapped_column(paths):
    write_csv(paths["cache_path"], CACHE_HEADER[:-1], [row[:-1] for row in CACHE])

    with pytest.raises(SystemExit) as stop:
        get_fundamentals.build_fundamentals(**paths)

    assert "shares_outstanding" in str(stop.value)


def test_failure_leaves_the_previous_fundamentals_file_and_no_part_file(paths):
    paths["output_path"].write_text("old content\n")
    broken = [list(row) for row in CACHE]
    broken[-2][3] = "[1, 2"
    write_csv(paths["cache_path"], CACHE_HEADER, broken)

    with pytest.raises(Exception):
        get_fundamentals.build_fundamentals(**paths)

    assert paths["output_path"].read_text() == "old content\n"
    assert sorted(p.name for p in paths["output_path"].parent.iterdir()) == [
        "ciks.csv", "companyfacts_cache.csv", "fundamentals.csv", "market_cap_data.csv",
    ]


def test_success_replaces_the_previous_file_and_leaves_no_part_file(paths):
    paths["output_path"].write_text("old content\n")

    get_fundamentals.build_fundamentals(**paths)

    assert read_raw(paths["output_path"])[0] == EXPECTED_HEADER
    assert not list(paths["output_path"].parent.glob("*.part"))


def test_main_uses_the_default_paths_from_the_repo_root(paths, tmp_path, monkeypatch):
    shutil.copy(COLUMN_MAPPINGS, tmp_path / COLUMN_MAPPINGS.name)
    shutil.copy(DERIVATIVE_MAPPINGS, tmp_path / DERIVATIVE_MAPPINGS.name)
    monkeypatch.chdir(tmp_path)

    get_fundamentals.main()

    rows = read_rows(tmp_path / "sec_data" / "fundamentals.csv")
    assert len(rows) == len(CIKS)
    assert rows["AAA"]["operating_cash_flow_last_10years"] == "[100, 200]"


def one_ticker(paths, cache_row, market_cap):
    """Runs the step for one ticker and gives its output row."""
    write_csv(paths["ciks_path"], ["cik", "ticker", "company_name"], [("0000000101", "AAA", "Triple A Corp")])
    write_csv(paths["cache_path"], CACHE_HEADER, [cache_row])
    write_csv(paths["market_cap_path"], ["cik", "ticker", "market_cap"], [("0000000101", "AAA", market_cap)])
    get_fundamentals.build_fundamentals(**paths)
    return read_rows(paths["output_path"])["AAA"]


def test_lists_of_different_lengths_are_paired_from_the_end(paths):
    row = one_ticker(paths, (101, "[1]", "[-50, -20]", "[500, 1000, 2000]", "[5, 10, 20]", "[400, 500]",
                             "[100, 200]", "[0]", "[5]", "[1]"), "4000.0")

    assert cell(row, "operating_cash_flow_over_total_assets_last_10years") == [0.1, 0.1]
    assert cell(row, "debt_service_over_operating_cash_flow_last_10years") == [0.1, 0.1]


@pytest.mark.parametrize("market_cap", ["0.0", "0", "-5.0"])
def test_market_cap_of_zero_or_less_gives_no_market_cap_ratio(paths, market_cap):
    row = one_ticker(paths, CACHE[0], market_cap)

    assert row["market_cap_to_sales_last_10years"] == ""
    assert row["market_cap_over_operating_cash_flow_last_10years"] == ""
    assert cell(row, "operating_cash_flow_over_total_assets_last_10years") == [0.1, 0.2]


def test_header_only_cache_exits_non_zero_and_keeps_the_previous_output(paths):
    write_csv(paths["cache_path"], CACHE_HEADER, [])
    paths["output_path"].write_text("old content\n")

    with pytest.raises(SystemExit) as stop:
        get_fundamentals.build_fundamentals(**paths)

    assert stop.value.code not in (0, None)
    assert paths["output_path"].read_text() == "old content\n"
    assert not list(paths["output_path"].parent.glob("*.part"))


def test_header_only_cik_file_exits_non_zero_and_keeps_the_previous_output(paths):
    write_csv(paths["ciks_path"], ["cik", "ticker", "company_name"], [])
    paths["output_path"].write_text("old content\n")

    with pytest.raises(SystemExit) as stop:
        get_fundamentals.build_fundamentals(**paths)

    assert stop.value.code not in (0, None)
    assert paths["output_path"].read_text() == "old content\n"
    assert not list(paths["output_path"].parent.glob("*.part"))


def test_builds_with_no_market_cap_file_and_leaves_the_market_ratios_empty(paths):
    paths["market_cap_path"].unlink()

    get_fundamentals.build_fundamentals(**paths)

    rows = list(read_rows(paths["output_path"]).values())
    assert len(rows) > 0
    assert all(row["market_cap"] in ("", "nan") for row in rows)
    assert any(row["operating_cash_flow_over_total_assets_last_10years"] not in ("", "[]") for row in rows)
