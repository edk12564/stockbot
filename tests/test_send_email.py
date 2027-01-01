"""Tests for the result email: its content, its attached files, and the send."""
import csv
import datetime
import os

from send_email import build_success_message

TODAY = datetime.date(2026, 12, 31)

RATIO_COLUMNS = [
    "operating_cash_flow_over_total_assets_last_10years",
    "market_cap_over_operating_cash_flow_last_10years",
    "net_cash_for_investments_over_operating_cash_flow_last_10years",
    "debt_service_over_operating_cash_flow_last_10years",
    "market_cap_to_sales_last_10years",
]
HEADER = ["cik", "ticker"] + RATIO_COLUMNS


def write_screen(path, rows):
    """Write a screen result file with the given rows."""
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)


def success(tmp_path, **overrides):
    """Build a success email from files in a temporary folder."""
    args = dict(
        sender="from@example.com",
        recipient="to@example.com",
        today=TODAY,
        screen_path=tmp_path / "screen_results.csv",
        reports_dir=tmp_path / "reports",
        summary_path=tmp_path / "ingest_summary.json",
        summaries_dir=tmp_path / "summaries",
        report_format="md",
    )
    args.update(overrides)
    return build_success_message(**args)


def body_of(message):
    """Get the text body of an email."""
    return message.get_body(("plain",)).get_content()


def attachments_of(message):
    """Get the attached files of an email by name."""
    return {part.get_filename(): part.get_content() for part in message.iter_attachments()}


def test_success_subject_has_match_count_and_date(tmp_path):
    write_screen(
        tmp_path / "screen_results.csv",
        [
            [1, "AAA", "[0.1, 0.25]", "[9.0, 12.5]", "[-0.1]", "[0.05]", "[3.2]"],
            [2, "BBB", "[0.3]", "[8.0]", "[0.0]", "[0.1]", "[1.5]"],
        ],
    )
    message = success(tmp_path)
    assert message["Subject"] == "stockbot: 2 matches, 2026-12-31"
    assert message["From"] == "from@example.com"
    assert message["To"] == "to@example.com"


def test_success_body_has_one_line_per_ticker_with_last_ratio_values(tmp_path):
    write_screen(
        tmp_path / "screen_results.csv",
        [
            [1, "AAA", "[0.1, 0.25]", "[9.0, 12.5]", "[0.3, -0.1]", "[0.05]", "[3.2]"],
            [2, "BBB", "[0.3]", "[8.0]", "[0.0]", "[0.1]", "[1.5]"],
        ],
    )
    lines = body_of(success(tmp_path)).splitlines()
    aaa = [line for line in lines if line.startswith("AAA")]
    bbb = [line for line in lines if line.startswith("BBB")]
    assert len(aaa) == 1 and len(bbb) == 1
    for value in ["0.25", "12.5", "-0.1", "0.05", "3.2"]:
        assert value in aaa[0]
    assert "9" not in aaa[0]


def test_success_body_reads_a_list_that_holds_nan(tmp_path):
    write_screen(
        tmp_path / "screen_results.csv",
        [[1, "AAA", "[nan, 0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]],
    )
    line = [l for l in body_of(success(tmp_path)).splitlines() if l.startswith("AAA")][0]
    assert "0.25" in line


def test_zero_rows_says_no_company_passed(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [])
    message = success(tmp_path)
    assert message["Subject"] == "stockbot: 0 matches, 2026-12-31"
    assert "No company passed the screen" in body_of(message)


def test_missing_screen_file_says_no_company_passed(tmp_path):
    message = success(tmp_path)
    assert message["Subject"] == "stockbot: 0 matches, 2026-12-31"
    assert "No company passed the screen" in body_of(message)
    assert attachments_of(message) == {}


def test_body_shows_run_time_and_missing_cik_count(tmp_path):
    (tmp_path / "ingest_summary.json").write_text('{"missing_ciks": 42}')
    body = body_of(success(tmp_path, run_seconds=725.4))
    assert "Run time: 12 min 5 s" in body
    assert "CIKs with no SEC data: 42" in body


def test_body_omits_run_time_and_cik_count_when_not_known(tmp_path):
    body = body_of(success(tmp_path))
    assert "Run time" not in body
    assert "CIKs with no SEC data" not in body


def test_attaches_screen_results_and_reports_without_think_block(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text(
        "<think>\nsecret plan\nline two\n</think>\n\n# AAA report\nBuy.\n"
    )
    files = attachments_of(success(tmp_path))
    assert set(files) == {"screen_results.csv", "AAA_investment_report.md"}
    assert files["screen_results.csv"].startswith("cik,ticker,")
    report = files["AAA_investment_report.md"]
    assert "think" not in report and "secret plan" not in report
    assert report.startswith("# AAA report")
    assert "Buy." in report


def test_since_limits_reports_to_files_from_this_run(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    old = reports / "OLD_investment_report.md"
    new = reports / "NEW_investment_report.md"
    old.write_text("old")
    new.write_text("new")
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))
    assert set(attachments_of(success(tmp_path, since=2000.0))) == {"NEW_investment_report.md"}
    assert set(attachments_of(success(tmp_path))) == {
        "OLD_investment_report.md",
        "NEW_investment_report.md",
    }



from send_email import build_failure_message, main, send_with_retry  # noqa: E402
import smtplib  # noqa: E402

import pytest  # noqa: E402


def test_failure_message_has_subject_and_last_50_log_lines(tmp_path):
    log = tmp_path / "run.log"
    log.write_text("".join(f"line {i}\n" for i in range(1, 81)))
    message = build_failure_message("from@example.com", "to@example.com", TODAY, log_path=log)
    assert message["Subject"] == "stockbot: run FAILED, 2026-12-31"
    log_lines = [l for l in body_of(message).splitlines() if l.startswith("line ")]
    assert log_lines == [f"line {i}" for i in range(31, 81)]


def test_failure_message_handles_a_missing_log(tmp_path):
    message = build_failure_message(
        "from@example.com", "to@example.com", TODAY, log_path=tmp_path / "run.log"
    )
    assert message["Subject"] == "stockbot: run FAILED, 2026-12-31"
    assert "does not exist" in body_of(message)




def make_smtp(failures):
    """Build a fake mail server that refuses the first sends."""

    class FakeSMTP:
        """A fake mail server that records each step."""
        calls = []
        sent = []

        def __init__(self, host, port, timeout=None):
            """Open a fake connection and record it."""
            FakeSMTP.calls.append(("connect", host, port))

        def __enter__(self):
            """Start the fake connection."""
            return self

        def __exit__(self, *exc):
            """End the fake connection."""
            return False

        esmtp_features = {}

        def starttls(self):
            """Record the request for encryption."""
            FakeSMTP.calls.append(("starttls",))

        def ehlo(self):
            """Accept the greeting."""
            pass

        def login(self, user, password):
            """Record the login."""
            FakeSMTP.calls.append(("login", user, password))

        def send_message(self, message):
            """Keep the message, or refuse it."""
            if len([c for c in FakeSMTP.calls if c[0] == "login"]) <= failures:
                raise smtplib.SMTPDataError(554, b"refused")
            FakeSMTP.sent.append(message)

    return FakeSMTP


def a_message():
    """Build a small email to send."""
    return build_failure_message("from@example.com", "to@example.com", TODAY, log_path="none.log")


def test_send_uses_starttls_then_login_then_send():
    smtp = make_smtp(failures=0)
    sleeps = []
    ok = send_with_retry(a_message(), "smtp.test", 587, "u", "p", smtp_class=smtp, sleep=sleeps.append)
    assert ok is True
    assert smtp.calls == [("connect", "smtp.test", 587), ("starttls",), ("login", "u", "p")]
    assert len(smtp.sent) == 1
    assert sleeps == []


def test_send_retries_one_time_after_30_seconds():
    smtp = make_smtp(failures=1)
    sleeps = []
    ok = send_with_retry(a_message(), "smtp.test", 587, "u", "p", smtp_class=smtp, sleep=sleeps.append)
    assert ok is True
    assert sleeps == [30]
    assert len(smtp.sent) == 1


def test_send_gives_up_after_two_failures():
    smtp = make_smtp(failures=99)
    sleeps = []
    ok = send_with_retry(a_message(), "smtp.test", 587, "u", "p", smtp_class=smtp, sleep=sleeps.append)
    assert ok is False
    assert sleeps == [30]
    assert len([c for c in smtp.calls if c[0] == "connect"]) == 2


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    """A temporary run folder with all mail settings."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "from@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "hunter2-secret")
    monkeypatch.setenv("EMAIL_TO", "to@example.com")
    (tmp_path / "sec_data" / "screened_company_investment_reports").mkdir(parents=True)
    return tmp_path


def test_main_sends_success_email_and_does_not_print_settings(run_dir, capsys, monkeypatch):
    monkeypatch.setenv("EMAIL_REPORT_FORMAT", "md")
    write_screen(run_dir / "sec_data" / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    (run_dir / "sec_data" / "ingest_summary.json").write_text('{"missing_ciks": 7}')
    reports = run_dir / "sec_data" / "screened_company_investment_reports"
    (reports / "OLD_investment_report.md").write_text("old")
    (reports / "AAA_investment_report.md").write_text("<think>x</think>new\n")
    os.utime(reports / "OLD_investment_report.md", (1000, 1000))
    os.utime(reports / "AAA_investment_report.md", (5000, 5000))
    smtp = make_smtp(failures=0)

    code = main(["--run-seconds", "90", "--since", "4000"], smtp_class=smtp, sleep=lambda s: None)

    assert code == 0
    assert ("connect", "smtp.test", 587) in smtp.calls
    assert ("login", "from@example.com", "hunter2-secret") in smtp.calls
    message = smtp.sent[0]
    assert message["Subject"].startswith("stockbot: 1 matches, ")
    assert message["From"] == "from@example.com"
    assert message["To"] == "to@example.com"
    body = body_of(message)
    assert "Run time: 1 min 30 s" in body
    assert "CIKs with no SEC data: 7" in body
    assert attachments_of(message) == {
        "screen_results.csv": (run_dir / "sec_data" / "screen_results.csv").read_text(),
        "AAA_investment_report.md": "new\n",
    }
    out = capsys.readouterr()
    for secret in ["hunter2-secret", "smtp.test", "from@example.com", "to@example.com"]:
        assert secret not in out.out + out.err


def test_main_failed_flag_sends_the_log_tail(run_dir):
    (run_dir / "custom.log").write_text("boom happened\n")
    smtp = make_smtp(failures=0)
    code = main(["--failed", "--log", "custom.log"], smtp_class=smtp, sleep=lambda s: None)
    assert code == 0
    assert "run FAILED" in smtp.sent[0]["Subject"]
    assert "boom happened" in body_of(smtp.sent[0])


def test_main_returns_1_when_both_tries_fail(run_dir, capsys):
    smtp = make_smtp(failures=99)
    sleeps = []
    code = main([], smtp_class=smtp, sleep=sleeps.append)
    assert code == 1
    assert sleeps == [30]
    assert "hunter2-secret" not in capsys.readouterr().out


def test_main_stops_when_a_setting_is_missing(run_dir, monkeypatch):
    monkeypatch.delenv("SMTP_PASSWORD")
    smtp = make_smtp(failures=0)
    with pytest.raises(SystemExit):
        main([], smtp_class=smtp, sleep=lambda s: None)
    assert smtp.calls == []


def test_login_refusal_is_reported_with_its_code_and_is_not_retried(capsys):
    import smtplib

    import send_email

    logins = []
    sleeps = []

    class RefusingSMTP:
        """A fake mail server that refuses each login."""
        esmtp_features = {"auth": "LOGIN PLAIN XOAUTH2"}

        def __init__(self, host, port, timeout=None):
            """Open a fake connection."""
            pass

        def __enter__(self):
            """Start the fake connection."""
            return self

        def __exit__(self, *exc):
            """End the fake connection."""
            return False

        def starttls(self):
            """Accept the request for encryption."""
            pass

        def ehlo(self):
            """Accept the greeting."""
            pass

        def login(self, user, password):
            """Refuse the login."""
            logins.append(self.esmtp_features["auth"])
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")

    ok = send_email.send_with_retry(
        send_email.new_message("a@example.com", "b@example.com", "s", "b", "<p>b</p>"),
        "smtp.example.com", 587, "a@example.com", "secret-pw",
        smtp_class=RefusingSMTP, sleep=sleeps.append,
    )
    out = capsys.readouterr().out
    assert ok is False
    assert logins == ["PLAIN"]
    assert sleeps == []
    assert "535" in out
    assert "secret-pw" not in out


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def docx_reports(tmp_path, report_format):
    """Build a success email from one report and open its Word files."""
    import io

    from docx import Document

    write_screen(tmp_path / "screen_results.csv", [])
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text("<think>secret plan</think># AAA\n\nBuy **now**.\n")
    message = success(tmp_path, report_format=report_format)
    parts = {part.get_filename(): part for part in message.iter_attachments()}
    docs = {
        name: Document(io.BytesIO(part.get_content()))
        for name, part in parts.items() if name.endswith(".docx")
    }
    return parts, docs


def test_docx_format_attaches_one_word_file_for_each_report(tmp_path):
    parts, docs = docx_reports(tmp_path, "docx")
    assert set(parts) == {"screen_results.csv", "AAA_investment_report.docx"}
    assert parts["AAA_investment_report.docx"].get_content_type() == DOCX_TYPE
    texts = [p.text for p in docs["AAA_investment_report.docx"].paragraphs]
    assert texts == ["AAA", "Buy now."]


def test_both_format_attaches_the_word_file_and_the_markdown_file(tmp_path):
    parts, _ = docx_reports(tmp_path, "both")
    assert set(parts) == {"screen_results.csv", "AAA_investment_report.docx", "AAA_investment_report.md"}


def test_docx_is_the_default_format_of_main(run_dir):
    reports = run_dir / "sec_data" / "screened_company_investment_reports"
    (reports / "AAA_investment_report.md").write_text("# AAA\n")
    smtp = make_smtp(failures=0)
    assert main([], smtp_class=smtp, sleep=lambda s: None) == 0
    names = [part.get_filename() for part in smtp.sent[0].iter_attachments()]
    assert names == ["AAA_investment_report.docx"]


def test_main_stops_on_a_report_format_that_is_not_known(run_dir, monkeypatch):
    monkeypatch.setenv("EMAIL_REPORT_FORMAT", "pdf")
    with pytest.raises(SystemExit):
        main([], smtp_class=make_smtp(failures=0), sleep=lambda s: None)



def test_report_that_does_not_convert_falls_back_to_markdown(tmp_path, monkeypatch, capsys):
    import report_docx

    real = report_docx.markdown_to_docx

    def convert(text, title=None):
        """A converter that fails on one report."""
        if "BAD" in text:
            raise ValueError("secret text of the report")
        return real(text, title=title)

    monkeypatch.setattr(report_docx, "markdown_to_docx", convert)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text("# AAA\n")
    (reports / "BBB_investment_report.md").write_text("# BAD\n")
    parts = attachments_of(success(tmp_path, report_format="docx"))
    assert set(parts) == {"AAA_investment_report.docx", "BBB_investment_report.md"}
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert "BBB_investment_report.md" in out and "ValueError" in out
    assert "secret text" not in out


def test_failed_conversion_in_both_format_attaches_the_markdown_one_time(tmp_path, monkeypatch):
    import report_docx

    def convert(text, title=None):
        """A converter that always fails."""
        raise RuntimeError("no")

    monkeypatch.setattr(report_docx, "markdown_to_docx", convert)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text("# AAA\n")
    names = [p.get_filename() for p in success(tmp_path, report_format="both").iter_attachments()]
    assert names == ["AAA_investment_report.md"]


def test_report_with_a_control_character_is_still_a_word_file(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text("# AAA\n\nBuy\x00 now\x1f.\n")
    parts = attachments_of(success(tmp_path, report_format="docx"))
    assert set(parts) == {"AAA_investment_report.docx"}


def test_failure_message_reads_only_the_end_of_a_large_log(tmp_path, monkeypatch):
    log = tmp_path / "run.log"
    with open(log, "w") as f:
        f.write("x" * 3_000_000 + "\n")
        f.writelines(f"line {i}\n" for i in range(1, 81))
    read_sizes = []
    real_open = open

    def spy_open(*args, **kwargs):
        """Open a file and record the size of each read."""
        handle = real_open(*args, **kwargs)
        real_read = handle.read

        class Spy:
            """A file that records the size of each read."""
            def __getattr__(self, name):
                """Pass all other use to the real file."""
                return getattr(handle, name)

            def __enter__(self):
                """Start the fake connection."""
                return self

            def __exit__(self, *exc):
                """Close the real file."""
                handle.close()

            def read(self, *a):
                """Read from the real file and record the size."""
                data = real_read(*a)
                read_sizes.append(len(data))
                return data

        return Spy()

    monkeypatch.setattr("builtins.open", spy_open)
    monkeypatch.setattr(
        "pathlib.Path.read_text", lambda *a, **k: pytest.fail("the full log was read")
    )
    message = build_failure_message("from@example.com", "to@example.com", TODAY, log_path=log)
    monkeypatch.undo()
    log_lines = [l for l in body_of(message).splitlines() if l.startswith("line ")]
    assert log_lines == [f"line {i}" for i in range(31, 81)]
    assert read_sizes and sum(read_sizes) <= 64 * 1024


def test_failure_message_keeps_a_log_with_bytes_that_are_not_utf8(tmp_path):
    log = tmp_path / "run.log"
    log.write_bytes(b"first\n\xff\xfe bad\nlast\n")
    body = body_of(build_failure_message("from@example.com", "to@example.com", TODAY, log_path=log))
    assert "first" in body and "last" in body


def test_reports_past_the_size_limit_are_left_out_and_the_body_says_so(tmp_path, monkeypatch):
    import send_email

    monkeypatch.setattr(send_email, "MAX_ATTACHMENT_BYTES", 2500)
    reports = tmp_path / "reports"
    reports.mkdir()
    for name in ["AAA", "BBB", "CCC", "DDD"]:
        (reports / f"{name}_investment_report.md").write_text("x" * 1000)
    message = success(tmp_path)
    assert set(attachments_of(message)) == {"AAA_investment_report.md", "BBB_investment_report.md"}
    body = body_of(message)
    line = [l for l in body.splitlines() if "left out" in l]
    assert len(line) == 1
    assert "2 reports" in line[0]
    assert str(reports) in line[0]


def test_body_has_no_size_line_when_all_reports_fit(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "AAA_investment_report.md").write_text("x" * 1000)
    assert "left out" not in body_of(success(tmp_path))


def test_size_limit_is_18_mb_and_the_default_place_is_the_reports_folder():
    import send_email

    assert send_email.MAX_ATTACHMENT_BYTES == 18 * 1024 * 1024
    assert send_email.REPORTS_DIR == "sec_data/screened_company_investment_reports"


def html_of(message):
    """Get the HTML body of an email."""
    return message.get_body(("html",)).get_content()


def test_success_email_has_an_html_body_with_the_matches_and_no_run_facts(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    (tmp_path / "ingest_summary.json").write_text('{"missing_ciks": 966}')
    html = html_of(success(tmp_path, run_seconds=185))
    assert "1 company passed the screen." in html
    assert ">AAA</a>" in html and ">12.5<" in html and ">25%<" in html
    assert "3 min 5 s" not in html
    assert "966" not in html
    assert "3 min 5 s" in body_of(success(tmp_path, run_seconds=185))


def test_success_email_keeps_the_plain_body_and_the_attachments_with_html(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    message = success(tmp_path)
    assert "AAA: OCF/assets 0.25" in body_of(message)
    assert set(attachments_of(message)) == {"screen_results.csv"}


def test_failure_email_has_an_html_body_with_the_log_tail(tmp_path):
    log = tmp_path / "run.log"
    log.write_text("first\nboom <bad>\n")
    html = html_of(build_failure_message("from@example.com", "to@example.com", TODAY, log_path=log))
    assert "The run failed." in html
    assert "boom &lt;bad&gt;" in html


def test_matches_are_ordered_by_cash_return_on_assets_with_the_highest_first(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [
        [1, "LOW", "[0.16]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"],
        [2, "NONE", "[None]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"],
        [3, "HIGH", "[0.40]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"],
        [4, "MID", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"],
    ])
    message = success(tmp_path)
    html = html_of(message)
    body = body_of(message)
    order = ["HIGH", "MID", "LOW", "NONE"]
    assert sorted(order, key=lambda ticker: html.index(f">{ticker}</a>")) == order
    assert sorted(order, key=lambda ticker: body.index(f"{ticker}: ")) == order


def write_summary(tmp_path, ticker, text):
    """Write the email summary file of one company."""
    (tmp_path / "summaries").mkdir(exist_ok=True)
    path = tmp_path / "summaries" / f"{ticker}.md"
    path.write_text(text)
    return path


def test_email_summary_of_a_company_is_in_both_bodies_and_is_not_attached(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    write_summary(tmp_path, "AAA", "<think>plan</think>Case: The cash flow is high.\nValue trap: No.\n")
    message = success(tmp_path)
    assert "<b>Case.</b> The cash flow is high." in html_of(message)
    assert "Case: The cash flow is high." in body_of(message)
    assert "plan" not in html_of(message) and "plan" not in body_of(message)
    assert set(attachments_of(message)) == {"screen_results.csv"}


def test_email_summary_from_an_earlier_run_is_not_used(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "AAA", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    path = write_summary(tmp_path, "AAA", "Case: Old text.")
    os.utime(path, (1000, 1000))
    assert "Old text" not in html_of(success(tmp_path, since=2000))


def test_ticker_that_is_not_safe_for_a_path_reads_no_summary(tmp_path):
    write_screen(tmp_path / "screen_results.csv", [[1, "../x", "[0.25]", "[12.5]", "[-0.1]", "[0.05]", "[3.2]"]])
    (tmp_path / "x.md").write_text("Case: Outside text.")
    (tmp_path / "summaries").mkdir()
    assert "Outside text" not in html_of(success(tmp_path))
