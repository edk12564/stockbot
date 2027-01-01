"""Tests for the pipeline runner: it runs the steps in order, then sends one email."""
import json
import sys
import time

import pytest

import run_pipeline

FAKE_EMAIL = """\
import json, sys
from pathlib import Path
here = Path(__file__).parent
with open(here / "calls.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
sys.exit(int((here / "email_exit").read_text()) if (here / "email_exit").exists() else 0)
"""


@pytest.fixture
def env(tmp_path):
    """A temporary folder with a fake email script that records each call."""
    script = tmp_path / "send_email.py"
    script.write_text(FAKE_EMAIL)

    class Env:
        """A handle to run the pipeline and to read the email calls."""
        log = tmp_path / "run.log"

        def run(self, *codes):
            """Run the pipeline with one step for each code text."""
            return run_pipeline.run(
                steps=[[sys.executable, "-c", code] for code in codes],
                email_script=str(script),
                log_path=str(self.log),
            )

        def calls(self):
            """Get the arguments of each email call."""
            path = tmp_path / "calls.jsonl"
            if not path.exists():
                return []
            return [json.loads(line) for line in path.read_text().splitlines()]

        def email_exits_with(self, code):
            """Set the exit code of the fake email script."""
            (tmp_path / "email_exit").write_text(str(code))

    return Env()


def test_success_sends_one_success_email_and_exits_zero(env):
    assert env.run("pass") == 0
    calls = env.calls()
    assert len(calls) == 1
    assert "--failed" not in calls[0]


def test_success_email_gets_run_seconds_and_start_epoch(env):
    before = time.time()
    env.run("import time; time.sleep(1.1)")
    after = time.time()
    args = env.calls()[0]
    seconds = float(args[args.index("--run-seconds") + 1])
    since = float(args[args.index("--since") + 1])
    assert 1.0 <= seconds <= after - before
    assert before - 1 <= since <= before + 1


def test_failure_sends_only_the_failure_email_and_exits_non_zero(env):
    assert env.run("import sys; sys.exit(3)") != 0
    assert env.calls() == [["--failed", "--log", str(env.log)]]


def test_log_file_holds_stdout_and_stderr_of_the_pipeline(env):
    env.run("import sys; print('to-out'); print('to-err', file=sys.stderr)")
    text = env.log.read_text()
    assert "to-out" in text
    assert "to-err" in text


def test_log_file_is_replaced_on_each_run(env):
    env.run("print('first-run')")
    env.run("print('second-run')")
    text = env.log.read_text()
    assert "second-run" in text
    assert "first-run" not in text


def test_email_failure_after_good_pipeline_exits_non_zero_and_sends_no_second_email(env):
    env.email_exits_with(1)
    assert env.run("pass") != 0
    assert len(env.calls()) == 1
    assert "--failed" not in env.calls()[0]


def test_email_failure_after_bad_pipeline_exits_non_zero(env):
    env.email_exits_with(1)
    assert env.run("import sys; sys.exit(2)") != 0
    assert env.calls() == [["--failed", "--log", str(env.log)]]


def test_pipeline_command_that_does_not_exist_sends_the_failure_email(env):
    code = run_pipeline.run(
        steps=[["no-such-command-stockbot"]],
        email_script=str(env.log.parent / "send_email.py"),
        log_path=str(env.log),
    )
    assert code != 0
    assert env.calls() == [["--failed", "--log", str(env.log)]]
    assert "no-such-command-stockbot" in env.log.read_text()


def test_steps_run_in_order(env):
    assert env.run("print('step-a')", "print('step-b')", "print('step-c')") == 0
    text = env.log.read_text()
    assert text.index("step-a") < text.index("step-b") < text.index("step-c")


def test_run_stops_at_the_first_step_that_fails(env):
    assert env.run("print('step-a')", "import sys; sys.exit(4)", "print('never-runs')") != 0
    text = env.log.read_text()
    assert "step-a" in text
    assert "exit code 4" in text
    assert "never-runs" not in text
    assert env.calls() == [["--failed", "--log", str(env.log)]]


def test_step_list_gets_the_market_caps_after_the_prescreen():
    names = [" ".join(part.rsplit("/", 1)[-1] for part in step[1:]) or step[0] for step in run_pipeline.STEPS]
    assert names == [
        "get_ciks.py",
        run_pipeline.INGEST,
        "get_fundamentals.py",
        "screener.py --prescreen",
        "get_market_cap.py --tickers prescreen_tickers.csv",
        "get_fundamentals.py",
        "screener.py",
        "download_10k.py",
        "investment_report.py",
    ]


def test_since_is_the_start_time_rounded_down(env, monkeypatch):
    monkeypatch.setattr(run_pipeline.time, "time", lambda: 1000.7)
    env.run("pass")
    args = env.calls()[0]
    assert args[args.index("--since") + 1] == "1000"
