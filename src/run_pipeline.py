"""Entry point of the container. Runs every pipeline step in order and stops at the first failure.
Writes the run log, then sends one email: the run result or the failure.

The market cap request is slow, so it comes after a prescreen on the SEC data.
Only the companies that pass the prescreen get a market cap. Then the fundamentals
step runs a second time to add the market cap ratios.
"""
import math
import os
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent
INGEST = os.getenv("INGEST") or "ingest"

PRESCREEN_PATH = "sec_data/prescreen_tickers.csv"

STEPS = [
    [sys.executable, str(SRC / "get_ciks.py")],
    [INGEST],
    [sys.executable, str(SRC / "get_fundamentals.py")],
    [sys.executable, str(SRC / "screener.py"), "--prescreen"],
    [sys.executable, str(SRC / "get_market_cap.py"), "--tickers", PRESCREEN_PATH],
    [sys.executable, str(SRC / "get_fundamentals.py")],
    [sys.executable, str(SRC / "screener.py")],
    [sys.executable, str(SRC / "download_10k.py")],
    [sys.executable, str(SRC / "investment_report.py")],
]
EMAIL_SCRIPT = str(SRC / "send_email.py")
LOG_PATH = os.getenv("RUN_LOG") or "run.log"


def run_steps(steps, log):
    """Run the steps in order and log their output. Return the first failed exit code, or 0."""
    for step in steps:
        log.write(f"== step: {' '.join(step)}\n")
        log.flush()
        try:
            code = subprocess.run(step, stdout=log, stderr=subprocess.STDOUT).returncode
        except OSError as error:
            log.write(f"error in run_pipeline: could not start {step[0]}: {error}\n")
            code = 127
        if code != 0:
            log.write(f"== step failed with exit code {code}: {' '.join(step)}\n")
            return code
    return 0


def run(steps=STEPS, email_script=EMAIL_SCRIPT, log_path=LOG_PATH):
    """Run the pipeline and send the email. Return 0 only if both pass."""
    start = time.time()
    with open(log_path, "w") as log:
        pipeline_code = run_steps(steps, log)
    elapsed = time.time() - start

    if pipeline_code == 0:
        email_args = ["--run-seconds", f"{elapsed:.0f}", "--since", str(math.floor(start))]
    else:
        email_args = ["--failed", "--log", str(log_path)]
    email_code = subprocess.run([sys.executable, email_script, *email_args]).returncode

    print(f"pipeline exit code {pipeline_code}, email exit code {email_code}, {elapsed:.0f} s")
    return 1 if pipeline_code != 0 or email_code != 0 else 0


if __name__ == "__main__":
    sys.exit(run())
