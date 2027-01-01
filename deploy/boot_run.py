"""Run the monthly pipeline when the cloud machine boots, then shut the machine down.

A cron entry on the machine starts this file. A HOLD file stops the run and the shutdown.
"""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

WORKDIR = Path("/opt/stockbot")
HOLD_FILE = WORKDIR / "HOLD"
LOG_FILE = WORKDIR / "boot_run.log"
CONTAINER_NAME = "stockbot"
RUN_COMMAND = ("docker", "compose", "run", "--rm", "--build", "--name", CONTAINER_NAME, "pipeline")
REMOVE_OLD_COMMAND = ("docker", "rm", "-f", CONTAINER_NAME)
SHUTDOWN_COMMAND = ("sudo", "shutdown", "-h", "now")
FAIL_SHUTDOWN_DELAY_MINUTES = 15
FAIL_SHUTDOWN_COMMAND = ("sudo", "shutdown", "-h", "+%d" % FAIL_SHUTDOWN_DELAY_MINUTES)
DOCKER_CHECK_COMMAND = ("docker", "info")
DOCKER_CHECK_TRIES = 30
DOCKER_CHECK_SLEEP_SECONDS = 5


def _log(log, message):
    """Write one line with the time to the log."""
    log.write("[%s] boot_run: %s\n" % (datetime.now().isoformat(timespec="seconds"), message))
    log.flush()


def _wait_for_docker(log, runner, sleep):
    """Wait until Docker is ready. Return False if Docker does not start in time."""
    for _ in range(DOCKER_CHECK_TRIES):
        result = runner(
            list(DOCKER_CHECK_COMMAND),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            return True
        sleep(DOCKER_CHECK_SLEEP_SECONDS)
    return False


def _remove_old_container(log, runner, workdir):
    """Remove a container that an earlier run left on the machine."""
    try:
        runner(list(REMOVE_OLD_COMMAND), cwd=str(workdir), stdout=log, stderr=subprocess.STDOUT)
    except Exception as error:
        _log(log, "old container not removed: %r" % (error,))


def run(
    hold_file=HOLD_FILE,
    workdir=WORKDIR,
    log_file=LOG_FILE,
    run_command=RUN_COMMAND,
    shutdown_command=SHUTDOWN_COMMAND,
    fail_shutdown_command=FAIL_SHUTDOWN_COMMAND,
    runner=subprocess.run,
    sleep=time.sleep,
):
    """Run the pipeline one time, then shut the machine down. Return the exit code.

    A failed run delays the shutdown, so that a person has time to connect.
    """
    with open(log_file, "a") as log:
        if Path(hold_file).exists():
            _log(log, "HOLD file %s exists, no run and no shutdown" % hold_file)
            return 0
        code = 1
        try:
            if _wait_for_docker(log, runner, sleep):
                _remove_old_container(log, runner, workdir)
                _log(log, "start: %s" % " ".join(run_command))
                result = runner(
                    list(run_command),
                    cwd=str(workdir),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                code = result.returncode
                _log(log, "pipeline exit code %d" % code)
            else:
                _log(log, "docker is not ready, no run")
        except Exception as error:
            _log(log, "pipeline did not run: %r" % (error,))
        finally:
            if code == 0:
                command = shutdown_command
                _log(log, "run passed, shutdown now: %s" % " ".join(command))
            else:
                command = fail_shutdown_command
                _log(log, "run failed, shutdown in %d minutes: %s"
                     % (FAIL_SHUTDOWN_DELAY_MINUTES, " ".join(command)))
            runner(list(command))
        return code


if __name__ == "__main__":
    sys.exit(run())
