"""Set up the monthly pipeline run on one Google Cloud virtual machine.

The default mode is a dry run that only prints the commands. Add `--apply` to make real changes.
"""
import argparse
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REMOTE_DIR = "/opt/stockbot"
CRON_FILE = "/etc/cron.d/stockbot"
CRON_LINE = "@reboot root python3 %s/deploy/boot_run.py" % REMOTE_DIR

DEFAULT_FILES = [
    "Dockerfile",
    "compose.yaml",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    ".dockerignore",
    "README.md",
    "edgar_column_mappings.json",
    "fundamentals_derivative_mapping.json",
    "src",
    "ingest",
    "deploy",
]

PROTECTED_NAMES = (".env", "sec_data", "chroma_db")
IGNORE_PATTERNS = ("__pycache__", ".pytest_cache", "*.pyc")
STAGING_PLACEHOLDER = "STAGING_DIR"

EPILOG = """\
Steps (each step is a subcommand, run one step again when it fails):
  create-vm       create the virtual machine
  install-docker  install Docker and the compose plugin on the machine
  copy-files      replace the repo files in /opt/stockbot with a clean copy
  copy-env        copy .env to /opt/stockbot/.env with mode 600
  install-cron    install the @reboot entry that runs deploy/boot_run.py
  schedule        create the monthly instance schedule and attach it
  stop-vm         stop the machine, the schedule starts only a stopped machine
  all             run all steps in this order

Permission for the instance schedule:
  The Compute Engine service agent starts the machine, not your account.
  Its name is service-PROJECT_NUMBER@compute-system.iam.gserviceaccount.com.
  It needs the permission compute.instances.start on the project.
  Give it a custom role with that permission, or the role
  roles/compute.instanceAdmin.v1. Without the permission, the `schedule`
  step fails when it attaches the schedule.

The machine has no service account. Code on the machine gets no project token.
The `model` service in compose.yaml pulls the Ollama model on each run.
The script does not read or print the content of .env.
"""


def _scope(args):
    """Return the project and zone flags."""
    return ["--project", args.project, "--zone", args.zone]


def _ssh(args, remote_command):
    """Return the command that runs a shell command on the machine."""
    return ["gcloud", "compute", "ssh", args.instance] + _scope(args) + ["--command", remote_command]


def create_vm(args):
    """Return the command that creates the machine, with no service account."""
    return [[
        "gcloud", "compute", "instances", "create", args.instance,
        "--project", args.project,
        "--zone", args.zone,
        "--machine-type", args.machine_type,
        "--image-family", args.image_family,
        "--image-project", args.image_project,
        "--boot-disk-size", "%dGB" % args.disk_size_gb,
        "--no-service-account",
        "--no-scopes",
    ]]


def install_docker(args):
    """Return the command that installs Docker and the compose plugin on the machine.

    VERIFY: Debian 12 images have curl. If not, add `sudo apt-get install -y curl`.
    """
    return [_ssh(args, "curl -fsSL https://get.docker.com | sudo sh")]


def _local_files(args):
    """Return the local paths of the files to send."""
    return [Path(args.repo_root) / name for name in args.files]


def _bad_file_names(args):
    """Return the file names that are not safe to send."""
    bad = []
    for name in args.files:
        parts = Path(name).parts
        if Path(name).is_absolute() or not parts or ".." in parts or parts[0] in PROTECTED_NAMES:
            bad.append(name)
    return bad


def _remote_dirs_to_remove(args):
    """Return the directories on the machine that the copy replaces."""
    bad = _bad_file_names(args)
    names = [Path(name).name for name, path in zip(args.files, _local_files(args))
             if name not in bad and path.is_dir()]
    return ["%s/%s" % (REMOTE_DIR, shlex.quote(name)) for name in names if name not in PROTECTED_NAMES]


def _stage_files(args, staging):
    """Make a clean local copy of the files, without cache files."""
    for name, path in zip(args.files, _local_files(args)):
        target = Path(staging) / Path(name).name
        if path.is_dir():
            shutil.copytree(path, target, ignore=shutil.ignore_patterns(*IGNORE_PATTERNS))
        else:
            shutil.copy2(path, target)


def copy_files(args):
    """Return the commands that replace the repo files on the machine with a clean copy."""
    mkdir = 'sudo mkdir -p %s && sudo chown "$(id -un)" %s' % (REMOTE_DIR, REMOTE_DIR)
    commands = [_ssh(args, mkdir)]
    remote_dirs = _remote_dirs_to_remove(args)
    if remote_dirs:
        commands.append(_ssh(args, "sudo rm -rf %s" % " ".join(remote_dirs)))
    staging = Path(getattr(args, "staging", None) or STAGING_PLACEHOLDER)
    scp = ["gcloud", "compute", "scp", "--recurse"]
    scp += [str(staging / Path(name).name) for name in args.files]
    scp += ["%s:%s/" % (args.instance, REMOTE_DIR)] + _scope(args)
    return commands + [scp]


def copy_env(args):
    """Return the commands that send the secrets file and keep it private."""
    remote_env = "%s/.env" % REMOTE_DIR
    local_env = str(Path(args.repo_root) / ".env")
    return [
        _ssh(args, "install -m 600 /dev/null %s" % remote_env),
        ["gcloud", "compute", "scp", local_env, "%s:%s" % (args.instance, remote_env)] + _scope(args),
        _ssh(args, "chmod 600 %s" % remote_env),
    ]


def install_cron(args):
    """Return the command that makes the machine run the pipeline at each boot."""
    remote = "echo '%s' | sudo tee %s > /dev/null && sudo chmod 644 %s" % (CRON_LINE, CRON_FILE, CRON_FILE)
    return [_ssh(args, remote)]


def _region(zone):
    """Return the region of a zone."""
    return zone.rsplit("-", 1)[0]


def schedule(args):
    """Return the commands that create the monthly start schedule and attach it.

    VERIFY: flag names --vm-start-schedule and --timezone.
    """
    policy = args.schedule_name or "%s-monthly-start" % args.instance
    return [
        [
            "gcloud", "compute", "resource-policies", "create", "instance-schedule", policy,
            "--project", args.project,
            "--region", _region(args.zone),
            "--vm-start-schedule", args.start_schedule,
            "--timezone", args.timezone,
        ],
        [
            "gcloud", "compute", "instances", "add-resource-policies", args.instance,
            "--project", args.project,
            "--zone", args.zone,
            "--resource-policies", policy,
        ],
    ]


def stop_vm(args):
    """Return the command that stops the machine, so that the schedule can start it."""
    return [["gcloud", "compute", "instances", "stop", args.instance] + _scope(args)]


STEPS = {
    "create-vm": create_vm,
    "install-docker": install_docker,
    "copy-files": copy_files,
    "copy-env": copy_env,
    "install-cron": install_cron,
    "schedule": schedule,
    "stop-vm": stop_vm,
}


def build_parser():
    """Build the command-line parser, with one subcommand for each step."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", required=True, help="Google Cloud project ID")
    common.add_argument("--zone", required=True, help="zone of the machine, for example us-central1-a")
    mode = common.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the commands only (default)")
    mode.add_argument("--apply", action="store_true", help="run the commands, this makes real changes")
    common.add_argument("--instance", default="stockbot", help="name of the machine (default: stockbot)")
    common.add_argument("--machine-type", default="e2-standard-4", help="4 CPUs and 16 GB (default: e2-standard-4)")
    common.add_argument("--image-family", default="debian-12")
    common.add_argument("--image-project", default="debian-cloud")
    common.add_argument("--disk-size-gb", type=int, default=50, help="boot disk size in GB (default: 50)")
    common.add_argument("--start-schedule", default="0 6 1 * *",
                        help='cron expression for the monthly start (default: "0 6 1 * *", day 1 of the month at 06:00)')
    common.add_argument("--timezone", default="UTC", help="IANA time zone of the schedule (default: UTC)")
    common.add_argument("--schedule-name", default=None, help="name of the schedule (default: INSTANCE-monthly-start)")
    common.add_argument("--repo-root", default=str(Path(__file__).resolve().parent.parent),
                        help="local repo directory (default: the parent of deploy/)")
    common.add_argument("--files", nargs="+", default=DEFAULT_FILES,
                        help="files and directories that copy-files sends, relative to the repo root")

    parser = argparse.ArgumentParser(
        prog="gce_setup.py",
        description="Set up the monthly stockbot run on one Compute Engine machine. "
                    "The default mode is a dry run. Add --apply to make real changes.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="step", required=True, metavar="STEP")
    for name in list(STEPS) + ["all"]:
        sub.add_parser(name, parents=[common])
    return parser


def _missing_local_files(args, step_names):
    """Return the local files that the steps need and that do not exist."""
    paths = []
    if "copy-files" in step_names:
        paths += _local_files(args)
    if "copy-env" in step_names:
        paths.append(Path(args.repo_root) / ".env")
    return [str(path) for path in paths if not path.exists()]


def main(argv=None, runner=subprocess.run, out=None):
    """Check the input, then print or run the steps. Return the exit code."""
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    step_names = list(STEPS) if args.step == "all" else [args.step]

    if "copy-files" in step_names:
        bad = _bad_file_names(args)
        for name in bad:
            print("copy-files does not send this name: %s" % name, file=out)
        if bad:
            print("Stop. Change --files. No command ran.", file=out)
            return 1

    missing = _missing_local_files(args, step_names)
    for path in missing:
        print("Local file not found: %s" % path, file=out)
    if missing and args.apply:
        print("Stop. Add the files or change --files. No command ran.", file=out)
        return 1

    if not args.apply:
        print("DRY RUN. No command runs. Add --apply to make real changes.", file=out)
        return _run_steps(args, step_names, runner, out)
    if "copy-files" not in step_names:
        return _run_steps(args, step_names, runner, out)
    args.staging = tempfile.mkdtemp(prefix="stockbot-staging-")
    try:
        _stage_files(args, args.staging)
        return _run_steps(args, step_names, runner, out)
    finally:
        shutil.rmtree(args.staging, ignore_errors=True)


def _run_steps(args, step_names, runner, out):
    """Print each command and, in apply mode, run it. Stop at the first failure."""
    for name in step_names:
        print("# step: %s" % name, file=out)
        for command in STEPS[name](args):
            print(shlex.join(command), file=out)
            if not args.apply:
                continue
            result = runner(command)
            if result.returncode != 0:
                print("Step %s failed with exit code %d. Correct the problem, then run this step again."
                      % (name, result.returncode), file=out)
                return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
