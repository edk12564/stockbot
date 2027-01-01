"""Tests for the HTML body of the run email."""
import datetime

from render_email import METRICS, render_failure_html, render_success_html

TODAY = datetime.date(2026, 12, 31)
ASSETS, PRICE_CASH, INVEST, INTEREST, PRICE_SALES = METRICS
VALUES = [(ASSETS, 0.25), (PRICE_CASH, 12.5), (INVEST, -0.1), (INTEREST, 0.05), (PRICE_SALES, 3.2)]


def test_header_has_the_long_date_and_the_match_count():
    html = render_success_html(TODAY, [("AAA", "1", VALUES), ("BBB", "2", VALUES)])
    assert "stockbot, Thursday, December 31, 2026" in html
    assert "2 companies passed the screen." in html


def test_headline_for_one_match_and_for_no_match():
    assert "1 company passed the screen." in render_success_html(TODAY, [("AAA", "1", VALUES)])
    assert "No company passed the screen." in render_success_html(TODAY, [])


def test_each_metric_of_a_company_is_one_table_row_with_a_plain_name():
    html = render_success_html(TODAY, [("AAA", "1", VALUES)])
    row = '<tr><td>{}</td><td class="v">{}</td></tr>'
    assert row.format("Cash return on assets", "25%") in html
    assert row.format("Price to cash flow", "12.5") in html
    assert row.format("Investment spending, share of cash flow", "10%") in html
    assert row.format("Interest, share of cash flow", "5%") in html
    assert row.format("Price to cost of sales", "3.2") in html


def test_investment_spending_of_zero_has_no_minus_sign():
    html = render_success_html(TODAY, [("AAA", "1", [(INVEST, 0.0)])])
    assert '<td class="v">0%</td>' in html


def test_value_that_is_not_known_shows_as_not_available():
    html = render_success_html(TODAY, [("AAA", "1", [(ASSETS, None)])])
    assert '<td class="v">n/a</td>' in html


def test_large_value_has_no_exponent():
    html = render_success_html(TODAY, [("AAA", "1", [(ASSETS, 12.345), (PRICE_CASH, 1234.5)])])
    assert '<td class="v">1,234%</td>' in html or '<td class="v">1,235%</td>' in html
    assert '<td class="v">1,234</td>' in html or '<td class="v">1,235</td>' in html
    assert "e+" not in html


def test_percent_sign_stays_and_multiple_sign_is_gone():
    html = render_success_html(TODAY, [("AAA", "1", VALUES)])
    assert "\u00d7" not in html
    assert "passes at 15% or more" in html
    assert "passes at 0% to 30%" in html
    assert "passes at 0% to 10%" in html
    assert "passes at 0 to 10<" in html


def test_ticker_links_to_the_sec_page_of_its_cik():
    html = render_success_html(TODAY, [("AAA", "320193", VALUES)])
    assert ">AAA</a>" in html
    assert "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&amp;CIK=320193&amp;type=10-K" in html


def test_ticker_has_no_link_when_the_cik_is_not_a_number():
    html = render_success_html(TODAY, [("AAA", 'x"><script>', VALUES)])
    assert "<a " not in html
    assert "<script>" not in html


def test_text_is_escaped():
    html = render_success_html(TODAY, [("<b>A", "1", VALUES)], note="<left out>")
    assert "<b>A" not in html and "<left out>" not in html
    assert "&lt;b&gt;A" in html and "&lt;left out&gt;" in html


def test_key_at_the_end_explains_each_metric_and_its_passing_range():
    html = render_success_html(TODAY, [("AAA", "1", VALUES)])
    key = html[html.index(">Key<"):]
    assert html.index(">Matches<") < html.index(">Key<")
    for metric in METRICS.values():
        assert metric.name in key
        assert metric.passes in key
        assert metric.meaning in key
    assert "cost of goods sold stands in for sales" in key


def test_page_has_no_run_section():
    html = render_success_html(TODAY, [("AAA", "1", VALUES)])
    assert ">Run<" not in html
    assert "Run time" not in html


def test_no_match_means_no_match_group_and_no_key():
    html = render_success_html(TODAY, [])
    assert ">Matches<" not in html
    assert ">Key<" not in html


def test_note_on_reports_left_out_is_in_the_header():
    html = render_success_html(TODAY, [("AAA", "1", VALUES)], note="3 reports were left out.")
    assert html.index("3 reports were left out.") < html.index(">Matches<")


def test_page_with_150_matches_is_below_the_gmail_size_limit():
    matches = [(f"T{n}", str(1000000 + n), VALUES) for n in range(150)]
    assert len(render_success_html(TODAY, matches).encode()) < 102_000


SUMMARY = "Case: The cash flow is <high>.\n**Value trap:** No.\n- A plain line."


def test_summary_shows_under_the_metrics_with_its_labels_in_bold():
    html = render_success_html(TODAY, [("AAA", "1", VALUES, SUMMARY)])
    assert '<p class="s"><b>Case.</b> The cash flow is &lt;high&gt;.</p>' in html
    assert '<p class="s"><b>Value trap.</b> No.</p>' in html
    assert '<p class="s">A plain line.</p>' in html
    assert html.index("Price to cost of sales") < html.index("<b>Case.</b>") < html.index(">Key<")


def test_company_with_no_summary_has_no_summary_text():
    html = render_success_html(TODAY, [("AAA", "1", VALUES, "")])
    assert '<p class="s">' not in html


def test_summaries_that_do_not_fit_the_gmail_limit_are_replaced_by_a_note():
    long_summary = "Case: " + "word " * 480
    matches = [(f"T{n}", str(1000000 + n), VALUES, long_summary) for n in range(60)]
    html = render_success_html(TODAY, matches)
    assert len(html.encode()) < 102_000
    assert html.count("<b>Case.</b>") >= 20
    assert "Read the attached report." in html
    assert html.index("<b>Case.</b>") < html.index("Read the attached report.")


def test_failure_page_has_the_headline_and_the_log_lines():
    html = render_failure_html(TODAY, "run.log", ["line one", "boom <bad>"])
    assert "stockbot, Thursday, December 31, 2026" in html
    assert "The run failed." in html
    assert "Last lines of run.log" in html
    assert "line one" in html
    assert "boom &lt;bad&gt;" in html


def test_failure_page_says_when_the_log_does_not_exist():
    html = render_failure_html(TODAY, "run.log", None)
    assert "The log file run.log does not exist." in html
