"""Renders the run email as HTML. The metric texts come first, then the builders, then the two pages.

The layout is a ledger: a narrow left column names the entry, the right column holds the text.
Each company shows one line per metric, then the short summary of its report.
A key at the end explains each metric.
The company rows use short style classes, because Gmail cuts an email larger than 102 KB.
A note replaces each summary that does not fit below that size.
"""
from collections import namedtuple
from html import escape

Metric = namedtuple("Metric", "name kind passes meaning sign", defaults=(1,))

METRICS = {
    "operating_cash_flow_over_total_assets_last_10years": Metric(
        "Cash return on assets", "percent", "15% or more",
        "Cash from operations divided by total assets. It shows how much cash the business "
        "makes from what it owns. Higher is better.",
    ),
    "market_cap_over_operating_cash_flow_last_10years": Metric(
        "Price to cash flow", "multiple", "0 to 10",
        "Market value divided by cash from operations. It is the price of each dollar of "
        "yearly cash. Lower is cheaper.",
    ),
    "net_cash_for_investments_over_operating_cash_flow_last_10years": Metric(
        "Investment spending, share of cash flow", "percent", "0% to 30%",
        "Net cash spent on equipment and acquisitions, divided by cash from operations. "
        "It shows how much of the cash the business must put back in. Lower leaves more "
        "cash for the owners. A company that sold more assets than it bought does not pass.",
        sign=-1,
    ),
    "debt_service_over_operating_cash_flow_last_10years": Metric(
        "Interest, share of cash flow", "percent", "0% to 10%",
        "Interest expense divided by cash from operations. It shows how much of the cash "
        "goes to lenders. Lower is safer.",
    ),
    "market_cap_to_sales_last_10years": Metric(
        "Price to cost of sales", "multiple", "0 to 10",
        "Market value divided by the cost of goods sold. The data has no revenue figure, "
        "so the cost of goods sold stands in for sales. Lower is cheaper.",
    ),
}
DATA_NOTE = (
    "Each value is the latest one from the 10-K filings of the company. "
    "The market value is the value on the day of the run."
)

SEC_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K"

INK = "#1a1a1a"
BODY = "#3a3d42"
QUIET = "#767b83"
RULE = "#e4e5e7"
ACCENT = "#2340d6"
TINT = "#eaf1ff"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
GUTTER = 76
STYLES = (
    f".e{{width:100%;margin:0;border-collapse:collapse;border-top:1px solid {RULE}}}"
    f".g{{width:{GUTTER}px;vertical-align:top;padding:12px 0}}"
    f".c{{padding:12px 0}}"
    f".t{{font-size:15px;line-height:22px;font-weight:600;color:{ACCENT};text-decoration:none}}"
    f".m{{width:100%;border-collapse:collapse;font-size:14px;line-height:22px;color:{BODY}}}"
    f".m td{{padding:0}}"
    f".m .v{{text-align:right;font-weight:600;color:{INK};white-space:nowrap;"
    f"font-variant-numeric:tabular-nums}}"
    f".s{{margin:9px 0 0;font-size:14px;line-height:21px;color:{BODY}}}"
    f".s b{{color:{INK}}}"
)
PAGE_LIMIT_BYTES = 98_000
SUMMARY_LABELS = ("Case", "Value trap", "Why it is cheap", "Strengths", "Weaknesses", "Events")
NO_SPACE_NOTE = (
    f'<p class="s" style="color:{QUIET}">The summary does not fit in this email. '
    "Read the attached report.</p>"
)


def long_date(day):
    """Return the date with the weekday and the month in words."""
    return f"{day:%A}, {day:%B} {day.day}, {day.year}"


def quiet(text, size=13):
    """Return the text in the small gray style."""
    return f'<span style="font-size:{size}px;line-height:20px;color:{QUIET};">{text}</span>'


def entry(gutter, content, space=14):
    """Return one ledger row."""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="margin:0 0 {space}px 0;"><tr>'
        f'<td width="{GUTTER}" valign="top" style="width:{GUTTER}px;padding-top:2px;">{gutter}</td>'
        f'<td valign="top">{content}</td></tr></table>'
    )


def group(title, content):
    """Return a titled group of rows, or nothing when the group is empty."""
    if not content:
        return ""
    return (
        f'<div style="margin:38px 0 20px 0;padding-top:14px;border-top:1px solid {RULE};'
        f'font-size:14px;line-height:20px;font-weight:600;color:{QUIET};">'
        f"<span>{escape(title)}</span></div>{content}"
    )


def header(day, headline, note=""):
    """Return the tinted block at the top of the page, with an optional warning line."""
    warning = ""
    if note:
        warning = (
            f'<div style="margin-top:10px;font-size:14px;line-height:21px;color:{BODY};">'
            f"{escape(note)}</div>"
        )
    return (
        f'<div style="padding:26px 26px 28px 26px;background:{TINT};border-radius:12px;">'
        f'<div style="font-size:14px;line-height:20px;color:{ACCENT};">'
        f"stockbot, {escape(long_date(day))}</div>"
        f'<div style="margin-top:8px;font-size:30px;line-height:36px;font-weight:700;'
        f'letter-spacing:-0.4px;color:{INK};">{escape(headline)}</div>{warning}</div>'
    )


def page(body):
    """Return the full HTML document around the body."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="color-scheme" content="light"><style>{STYLES}</style></head>'
        '<body style="margin:0;padding:0;background:#ffffff;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
        '<tr><td align="center" style="padding:36px 24px 48px 24px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:600px;font-family:{SANS};text-align:left;">'
        f"<tr><td>{body}</td></tr></table></td></tr></table></body></html>"
    )


def format_value(metric, number):
    """Return the number as a percent or as a plain ratio, or 'n/a'."""
    if number is None:
        return "n/a"
    number = number * metric.sign + 0.0
    if metric.kind == "percent":
        number *= 100
    text = f"{number:,.0f}" if abs(number) >= 100 else f"{number:.3g}"
    return text + ("%" if metric.kind == "percent" else "")


def ticker_cell(ticker, cik):
    """Return the ticker, with a link to its SEC filings when the CIK is a number."""
    label = escape(ticker)
    if not str(cik).isdigit():
        return f'<span class="t" style="color:{INK}">{label}</span>'
    return f'<a class="t" href="{escape(SEC_URL.format(cik=cik), quote=True)}">{label}</a>'


def summary_line(line):
    """Return one summary line as a paragraph, with a known label in bold."""
    text = line.replace("*", "").strip().lstrip("-# ").strip()
    if not text:
        return ""
    label, colon, rest = text.partition(":")
    for known in SUMMARY_LABELS:
        if colon and label.strip().lower() == known.lower():
            return f'<p class="s"><b>{known}.</b> {escape(rest.strip())}</p>'
    return f'<p class="s">{escape(text)}</p>'


def summary_block(summary):
    """Return the summary of one report as paragraphs."""
    return "".join(summary_line(line) for line in summary.splitlines())


def match_entry(ticker, cik, values, summary_html=""):
    """Return the row of one company: the ticker, one line per metric, then the summary."""
    lines = "".join(
        f'<tr><td>{escape(METRICS[column].name)}</td>'
        f'<td class="v">{escape(format_value(METRICS[column], number))}</td></tr>'
        for column, number in values
        if column in METRICS
    )
    return (
        f'<table class="e" role="presentation"><tr><td class="g">{ticker_cell(ticker, cik)}</td>'
        f'<td class="c"><table class="m">{lines}</table>{summary_html}</td></tr></table>'
    )


def metric_entry(metric):
    """Return the row that explains one metric and gives the range that passes the screen."""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="margin:0 0 18px 0;"><tr>'
        f'<td style="font-size:15px;line-height:23px;font-weight:600;color:{INK};">'
        f"{escape(metric.name)}</td>"
        f'<td align="right" style="white-space:nowrap;">'
        f'{quiet("passes at " + escape(metric.passes))}</td></tr>'
        f'<tr><td colspan="2" style="padding-top:3px;font-size:14px;line-height:22px;'
        f'color:{BODY};">{escape(metric.meaning)}</td></tr></table>'
    )


def metric_guide():
    """Return the key at the end of the page: what each metric means and the range that passes."""
    rows = "".join(metric_entry(metric) for metric in METRICS.values())
    note = f'<div style="margin-top:4px;">{quiet(escape(DATA_NOTE))}</div>'
    return group("Key", rows + note)


def fact_entry(label, text):
    """Return the row of one run fact."""
    content = f'<div style="font-size:15px;line-height:23px;color:{BODY};">{escape(text)}</div>'
    return entry(quiet(escape(label)), content)


def match_headline(count):
    """Return the large line that gives the number of matches."""
    if count == 0:
        return "No company passed the screen."
    if count == 1:
        return "1 company passed the screen."
    return f"{count} companies passed the screen."


def render_success_html(day, matches, note=""):
    """Return the result page: the match count, one row per company, and the key."""
    matches = [(tuple(match) + ("",))[:4] for match in matches]
    top = header(day, match_headline(len(matches)), note)
    guide = metric_guide() if matches else ""
    plain = [match_entry(ticker, cik, values) for ticker, cik, values, _ in matches]
    room = PAGE_LIMIT_BYTES - len(page(top + group("Matches", "".join(plain)) + guide).encode())
    room -= len(NO_SPACE_NOTE.encode()) * len(matches)
    entries = []
    for ticker, cik, values, summary in matches:
        block = summary_block(summary)
        cost = len(block.encode()) - len(NO_SPACE_NOTE.encode())
        if block and cost > room:
            block = NO_SPACE_NOTE
        elif block:
            room -= cost
        entries.append(match_entry(ticker, cik, values, block))
    return page(top + group("Matches", "".join(entries)) + guide)


def render_failure_html(day, log_name, log_lines):
    """Return the failure page with the end of the run log."""
    body = header(day, "The run failed.")
    if log_lines is None:
        return page(body + group("Log", fact_entry("", f"The log file {log_name} does not exist.")))
    lines = escape("\n".join(log_lines))
    log = (
        f'<pre style="margin:0;padding:16px 18px;background:#f6f7f8;border-radius:10px;'
        f"font-family:{MONO};font-size:12px;line-height:18px;color:{BODY};"
        f'white-space:pre-wrap;word-break:break-word;">{lines}</pre>'
    )
    return page(body + group(f"Last lines of {log_name}", log))
