"""Last pipeline step. Emails the run result: the screen matches and their reports, or the end of the log.
Reads sec_data/screen_results.csv, the investment reports, and the run log. Sends by SMTP.
The email has a plain-text body and an HTML body from render_email.py.
EMAIL_REPORT_FORMAT sets the report attachments: docx (default), md, or both.
"""
import argparse
import ast
import csv
import datetime
import json
import math
import os
import re
import smtplib
import sys
import time
from email.message import EmailMessage
from pathlib import Path

from render_email import render_failure_html, render_success_html

SCREEN_PATH = "sec_data/screen_results.csv"
REPORTS_DIR = "sec_data/screened_company_investment_reports"
SUMMARIES_DIR = "sec_data/screened_company_email_summaries"
SAFE_TICKER = re.compile(r"[A-Za-z0-9.\-]+")
SUMMARY_PATH = "sec_data/ingest_summary.json"
DEFAULT_LOG = "run.log"
LOG_TAIL_LINES = 50
LOG_TAIL_BYTES = 64 * 1024
MAX_ATTACHMENT_BYTES = 18 * 1024 * 1024
RETRY_SECONDS = 30
REPORT_FORMATS = ("docx", "md", "both")
DOCX_TYPE = ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document")

RATIOS = [
    ("OCF/assets", "operating_cash_flow_over_total_assets_last_10years"),
    ("mktcap/OCF", "market_cap_over_operating_cash_flow_last_10years"),
    ("invest/OCF", "net_cash_for_investments_over_operating_cash_flow_last_10years"),
    ("interest/OCF", "debt_service_over_operating_cash_flow_last_10years"),
    ("mktcap/sales", "market_cap_to_sales_last_10years"),
]

SORT_COLUMN = RATIOS[0][1]

THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def last_number(cell):
    """Return the latest value of a ratio cell as a number, or None."""
    try:
        values = ast.literal_eval(re.sub(r"\b(nan|inf)\b", "None", cell or ""))
        value = values[-1]
        if value is None or math.isnan(value):
            return None
        return float(value)
    except (ValueError, SyntaxError, TypeError, IndexError):
        return None


def last_value(cell):
    """Return the latest value of a ratio cell as text, or 'n/a'."""
    number = last_number(cell)
    return "n/a" if number is None else f"{number:.4g}"


def read_screen_rows(screen_path):
    """Return the screened companies as a list of rows."""
    path = Path(screen_path)
    if not path.exists():
        return []
    csv.field_size_limit(sys.maxsize)
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def ticker_line(row):
    """Return one summary line for a company: the ticker and its screener ratios."""
    ratios = ", ".join(f"{label} {last_value(row.get(column))}" for label, column in RATIOS)
    return f"{row.get('ticker', '?')}: {ratios}"


def cash_return_rank(row):
    """Return a sort key that puts the highest cash return on assets first and no value last."""
    number = last_number(row.get(SORT_COLUMN))
    return (number is None, -(number or 0))


def read_summary(summaries_dir, ticker, since):
    """Return the email summary of one company from this run, or an empty text."""
    if not SAFE_TICKER.fullmatch(ticker or ""):
        return ""
    path = Path(summaries_dir) / f"{ticker}.md"
    if not path.is_file():
        return ""
    if since is not None and path.stat().st_mtime < since:
        return ""
    return strip_think(path.read_text(errors="replace")).strip()


def match_of(row, summary=""):
    """Return the ticker, the CIK, the latest ratios, and the summary of a company for the HTML body."""
    values = [(column, last_number(row.get(column))) for _, column in RATIOS]
    return row.get("ticker", "?"), row.get("cik", ""), values, summary


def read_missing_ciks(summary_path):
    """Return the missing-CIK entry of the ingest summary, or None."""
    path = Path(summary_path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text()).get("missing_ciks")
    except (ValueError, AttributeError):
        return None


def format_run_time(seconds):
    """Return the run time as minutes and seconds."""
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest} s"


def strip_think(text):
    """Remove the reasoning block of the model from the report text."""
    return THINK_BLOCK.sub("", text).lstrip()


def new_message(sender, recipient, subject, body, html):
    """Return an email message with a plain-text body and an HTML body."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    message.add_alternative(html, subtype="html")
    return message


def report_attachments(report, report_format):
    """Return the attachments for one report. Use Markdown if the Word conversion fails."""
    text = strip_think(report.read_text(errors="replace"))
    parts = []
    with_markdown = report_format in ("md", "both")
    if report_format in ("docx", "both"):
        try:
            from report_docx import markdown_to_docx

            data = markdown_to_docx(text, title=report.stem.replace("_", " "))
            parts.append((data, dict(
                maintype=DOCX_TYPE[0], subtype=DOCX_TYPE[1], filename=report.with_suffix(".docx").name,
            )))
        except Exception as error:
            print(f"send_email: no Word file for {report.name}: {type(error).__name__}")
            with_markdown = True
    if with_markdown:
        parts.append((text, dict(subtype="markdown", filename=report.name)))
    return parts


def build_success_message(
    sender,
    recipient,
    today,
    screen_path=SCREEN_PATH,
    reports_dir=REPORTS_DIR,
    summary_path=SUMMARY_PATH,
    summaries_dir=SUMMARIES_DIR,
    run_seconds=None,
    since=None,
    report_format="docx",
):
    """Build the result email: the matches with their summaries, the run facts, and the attachments."""
    rows = sorted(read_screen_rows(screen_path), key=cash_return_rank)
    summaries = [read_summary(summaries_dir, row.get("ticker"), since) for row in rows]

    attachments = []
    total = 0
    screen = Path(screen_path)
    if screen.exists():
        content = screen.read_text()
        attachments.append((content, dict(subtype="csv", filename=screen.name)))
        total += len(content.encode())

    left_out = 0
    reports = Path(reports_dir)
    if reports.is_dir():
        for report in sorted(reports.iterdir()):
            if not report.is_file():
                continue
            if since is not None and report.stat().st_mtime < since:
                continue
            if left_out:
                left_out += 1
                continue
            parts = report_attachments(report, report_format)
            size = sum(len(c if isinstance(c, bytes) else c.encode()) for c, _ in parts)
            if total + size > MAX_ATTACHMENT_BYTES:
                left_out += 1
                continue
            attachments.extend(parts)
            total += size

    facts = []
    if run_seconds is not None:
        facts.append(("Run time", format_run_time(run_seconds)))
    missing_ciks = read_missing_ciks(summary_path)
    if missing_ciks is not None:
        facts.append(("CIKs with no SEC data", str(missing_ciks)))
    lines = []
    for row, summary in zip(rows, summaries):
        lines.append(ticker_line(row))
        if summary:
            lines.extend([summary, ""])
    lines = lines or ["No company passed the screen."]
    lines.append("")
    lines.extend(f"{label}: {text}" for label, text in facts)
    note = ""
    if left_out:
        note = (
            f"{left_out} reports were left out because the email was too large. "
            f"They are on disk in {reports}/"
        )
        lines.append(note)

    subject = f"stockbot: {len(rows)} matches, {today.isoformat()}"
    html = render_success_html(today, [match_of(row, text) for row, text in zip(rows, summaries)], note)
    message = new_message(sender, recipient, subject, "\n".join(lines) + "\n", html)
    for content, arguments in attachments:
        message.add_attachment(content, **arguments)
    return message


def read_log_tail(path):
    """Return the last lines of the log."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - LOG_TAIL_BYTES))
        data = f.read(LOG_TAIL_BYTES)
    return data.decode(errors="replace").splitlines()[-LOG_TAIL_LINES:]


def build_failure_message(sender, recipient, today, log_path=DEFAULT_LOG):
    """Build the failure email with the end of the run log."""
    path = Path(log_path)
    tail = read_log_tail(path) if path.exists() else None
    if tail is None:
        body = f"The log file {path.name} does not exist.\n"
    else:
        body = f"Last {LOG_TAIL_LINES} lines of {path.name}:\n\n" + "\n".join(tail) + "\n"
    subject = f"stockbot: run FAILED, {today.isoformat()}"
    html = render_failure_html(today, path.name, tail)
    return new_message(sender, recipient, subject, body, html)


def send_once(message, host, port, user, password, smtp_class):
    """Send the message over SMTP one time."""
    with smtp_class(host, port, timeout=60) as server:
        server.starttls()
        server.ehlo()
        if "PLAIN" in server.esmtp_features.get("auth", "").split():
            server.esmtp_features["auth"] = "PLAIN"
        server.login(user, password)
        server.send_message(message)


def send_with_retry(
    message, host, port, user, password, smtp_class=smtplib.SMTP, sleep=time.sleep
):
    """Send the message. Retry one time on failure. Return True on success."""
    for attempt in (1, 2):
        try:
            send_once(message, host, port, user, password, smtp_class)
            return True
        except smtplib.SMTPAuthenticationError as error:
            print(f"send_email: the SMTP server refused the login (code {error.smtp_code}). "
                  "Check SMTP_USER and SMTP_PASSWORD.")
            return False
        except (smtplib.SMTPException, OSError) as error:
            print(f"send_email: try {attempt} failed: {type(error).__name__}")
            if attempt == 1:
                sleep(RETRY_SECONDS)
    return False


def main(argv=None, smtp_class=smtplib.SMTP, sleep=time.sleep):
    """Build the email for the run and send it. Return the exit code."""
    parser = argparse.ArgumentParser(description="Send the stockbot run result by email.")
    parser.add_argument("--failed", action="store_true", help="send the failure email")
    parser.add_argument("--run-seconds", type=float, help="run time for the email body")
    parser.add_argument(
        "--since", type=float, help="attach only reports with mtime >= this unix time"
    )
    parser.add_argument("--log", default=DEFAULT_LOG, help="log file for the failure email")
    args = parser.parse_args(argv)

    from config import require

    host = require("SMTP_HOST")
    port = int(require("SMTP_PORT"))
    user = require("SMTP_USER")
    password = require("SMTP_PASSWORD")
    recipient = require("EMAIL_TO")
    report_format = (os.getenv("EMAIL_REPORT_FORMAT") or "docx").strip().lower()
    if report_format not in REPORT_FORMATS:
        raise SystemExit("EMAIL_REPORT_FORMAT must be docx, md, or both.")

    today = datetime.date.today()
    if args.failed:
        message = build_failure_message(user, recipient, today, log_path=args.log)
    else:
        message = build_success_message(
            user, recipient, today, run_seconds=args.run_seconds, since=args.since,
            report_format=report_format,
        )

    if not send_with_retry(message, host, port, user, password, smtp_class, sleep):
        print("send_email: the SMTP server did not accept the message")
        return 1
    print(f"send_email: sent '{message['Subject']}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
