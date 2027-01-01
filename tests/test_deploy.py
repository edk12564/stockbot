"""Tests for the deploy scripts. No test runs a cloud, container, or shutdown command."""
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy import boot_run

SHUTDOWN = ["sudo", "shutdown", "-h", "now"]
SHUTDOWN_LATER = ["sudo", "shutdown", "-h", "+15"]
PIPELINE = ["docker", "compose", "run", "--rm", "--build", "--name", "stockbot", "pipeline"]
REMOVE_OLD = ["docker", "rm", "-f", "stockbot"]
DOCKER_CHECK = ["docker", "info"]
REPO_ROOT = Path(__file__).resolve().parent.parent


class FakeRunner:
    """A fake command runner for the boot script."""

    def __init__(self, pipeline_code=0, pipeline_error=None, remove_code=0, docker_ready=True):
        """Set the result of each command."""
        self.calls = []
        self.pipeline_code = pipeline_code
        self.pipeline_error = pipeline_error
        self.remove_code = remove_code
        self.docker_ready = docker_ready

    def __call__(self, cmd, **kwargs):
        """Record the command and return its set result."""
        self.calls.append((list(cmd), kwargs))
        if list(cmd) == REMOVE_OLD:
            return SimpleNamespace(returncode=self.remove_code)
        if list(cmd) == DOCKER_CHECK:
            return SimpleNamespace(returncode=0 if self.docker_ready else 1)
        if list(cmd) == PIPELINE:
            if self.pipeline_error:
                raise self.pipeline_error
            if kwargs.get("stdout") is not None:
                kwargs["stdout"].write("pipeline output line\n")
            return SimpleNamespace(returncode=self.pipeline_code)
        return SimpleNamespace(returncode=0)

    @property
    def commands(self):
        """Get the recorded commands."""
        return [cmd for cmd, _ in self.calls]


def boot(tmp_path, runner):
    """Run the boot script in a temporary folder with no wait."""
    return boot_run.run(
        hold_file=tmp_path / "HOLD",
        workdir=tmp_path,
        log_file=tmp_path / "boot_run.log",
        runner=runner,
        sleep=lambda seconds: None,
    )


def test_boot_run_hold_file_skips_run_and_shutdown(tmp_path):
    (tmp_path / "HOLD").touch()
    runner = FakeRunner()

    code = boot(tmp_path, runner)

    assert code == 0
    assert runner.commands == []
    assert "HOLD" in (tmp_path / "boot_run.log").read_text()


def test_boot_run_pass_runs_pipeline_then_shuts_down(tmp_path):
    runner = FakeRunner(pipeline_code=0)

    code = boot(tmp_path, runner)

    assert code == 0
    assert PIPELINE in runner.commands
    assert runner.commands[-1] == SHUTDOWN
    pipeline_kwargs = next(kw for cmd, kw in runner.calls if cmd == PIPELINE)
    assert str(pipeline_kwargs["cwd"]) == str(tmp_path)
    log = (tmp_path / "boot_run.log").read_text()
    assert "pipeline output line" in log
    assert "exit code 0" in log


def test_boot_run_command_builds_the_image_and_names_the_container():
    assert list(boot_run.RUN_COMMAND) == PIPELINE


def test_boot_run_removes_an_old_container_before_the_run(tmp_path):
    runner = FakeRunner()

    boot(tmp_path, runner)

    assert runner.commands.index(REMOVE_OLD) < runner.commands.index(PIPELINE)


def test_boot_run_ignores_a_failed_remove_of_the_old_container(tmp_path):
    runner = FakeRunner(remove_code=1)

    code = boot(tmp_path, runner)

    assert code == 0
    assert PIPELINE in runner.commands
    assert runner.commands[-1] == SHUTDOWN


def test_boot_run_pass_logs_the_shutdown_case(tmp_path):
    boot(tmp_path, FakeRunner())

    assert "run passed, shutdown now" in (tmp_path / "boot_run.log").read_text()


def test_boot_run_fail_shuts_down_with_a_delay(tmp_path):
    runner = FakeRunner(pipeline_code=2)

    code = boot(tmp_path, runner)

    assert code == 2
    assert runner.commands[-1] == SHUTDOWN_LATER
    assert SHUTDOWN not in runner.commands
    log = (tmp_path / "boot_run.log").read_text()
    assert "exit code 2" in log
    assert "run failed, shutdown in 15 minutes" in log


def test_boot_run_shuts_down_with_a_delay_when_docker_is_missing(tmp_path):
    runner = FakeRunner(pipeline_error=FileNotFoundError("docker"))

    code = boot(tmp_path, runner)

    assert code != 0
    assert runner.commands[-1] == SHUTDOWN_LATER
    assert SHUTDOWN not in runner.commands


def test_boot_run_shuts_down_with_a_delay_when_docker_is_never_ready(tmp_path):
    runner = FakeRunner(docker_ready=False)

    code = boot(tmp_path, runner)

    assert code != 0
    assert PIPELINE not in runner.commands
    assert runner.commands[-1] == SHUTDOWN_LATER
    assert "docker is not ready" in (tmp_path / "boot_run.log").read_text()


def test_boot_run_appends_to_existing_log(tmp_path):
    (tmp_path / "boot_run.log").write_text("earlier run\n")

    boot(tmp_path, FakeRunner())

    assert (tmp_path / "boot_run.log").read_text().startswith("earlier run\n")



from deploy import gce_setup  # noqa: E402

SECRET = "sk-very-secret-value-123"
BASE = ["--project", "my-proj", "--zone", "us-central1-a"]


class GcloudRecorder:
    """A fake command runner that records each cloud command."""
    def __init__(self, fail_at=None):
        """Set which command fails, if any."""
        self.commands = []
        self.kwargs = []
        self.fail_at = fail_at

    def __call__(self, cmd, **kwargs):
        """Record the command and return its exit code."""
        self.commands.append(cmd)
        self.kwargs.append(kwargs)
        code = 1 if self.fail_at == len(self.commands) else 0
        return SimpleNamespace(returncode=code)


@pytest.fixture
def repo(tmp_path):
    """A small copy of the repo layout with a .env file that holds a secret."""
    (tmp_path / ".env").write_text("FINNHUB_API_KEY=%s\n" % SECRET)
    for name in ("Dockerfile", "compose.yaml"):
        (tmp_path / name).write_text("x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "screener.py").write_text("x")
    (tmp_path / "src" / "__pycache__").mkdir()
    (tmp_path / "src" / "__pycache__" / "screener.cpython-310.pyc").write_text("x")
    (tmp_path / "src" / "stale.pyc").write_text("x")
    (tmp_path / "src" / ".pytest_cache").mkdir()
    (tmp_path / "src" / ".pytest_cache" / "README.md").write_text("x")
    return tmp_path


class ScpRecorder(GcloudRecorder):
    """A fake command runner that also records each copied file."""

    def __init__(self):
        """Start with no copied files."""
        super().__init__()
        self.sent = []

    def __call__(self, cmd, **kwargs):
        """Record the command and its copied files."""
        if cmd[:3] == ["gcloud", "compute", "scp"]:
            for arg in cmd[3:]:
                source = Path(arg)
                if not source.exists():
                    continue
                self.sent.append(source.name)
                if source.is_dir():
                    self.sent += [str(Path(source.name) / p.relative_to(source)) for p in sorted(source.rglob("*"))]
        return super().__call__(cmd, **kwargs)


def run_cli(repo, args, runner=None):
    """Run the setup tool on the small repo and get its output."""
    runner = runner or GcloudRecorder()
    out = io.StringIO()
    code = gce_setup.main(
        list(args) + BASE + ["--repo-root", str(repo), "--files", "Dockerfile", "compose.yaml", "src"],
        runner=runner,
        out=out,
    )
    return code, out.getvalue(), runner


def flag_value(cmd, flag):
    """Get the value that follows a flag in a command."""
    return cmd[cmd.index(flag) + 1]


def test_dry_run_is_the_default_and_calls_no_subprocess(repo):
    code, output, runner = run_cli(repo, ["all"])

    assert code == 0
    assert runner.commands == []
    assert "gcloud compute instances create" in output
    assert "DRY RUN" in output


def test_apply_runs_each_command_as_an_argument_list(repo):
    code, _, runner = run_cli(repo, ["create-vm", "--apply"])

    assert code == 0
    assert len(runner.commands) == 1
    assert isinstance(runner.commands[0], list)
    assert all(isinstance(arg, str) for arg in runner.commands[0])
    assert runner.kwargs[0].get("shell") in (None, False)


def test_dry_run_and_apply_can_not_be_used_together(repo):
    with pytest.raises(SystemExit):
        run_cli(repo, ["create-vm", "--apply", "--dry-run"])


def test_project_and_zone_are_required(repo):
    with pytest.raises(SystemExit):
        gce_setup.main(["create-vm", "--zone", "us-central1-a"], runner=GcloudRecorder(), out=io.StringIO())
    with pytest.raises(SystemExit):
        gce_setup.main(["create-vm", "--project", "p"], runner=GcloudRecorder(), out=io.StringIO())


def test_create_vm_default_command(repo):
    _, _, runner = run_cli(repo, ["create-vm", "--apply"])

    assert runner.commands == [[
        "gcloud", "compute", "instances", "create", "stockbot",
        "--project", "my-proj",
        "--zone", "us-central1-a",
        "--machine-type", "e2-standard-4",
        "--image-family", "debian-12",
        "--image-project", "debian-cloud",
        "--boot-disk-size", "50GB",
        "--no-service-account",
        "--no-scopes",
    ]]


def test_create_vm_flags_change_the_command(repo):
    _, _, runner = run_cli(repo, [
        "create-vm", "--apply", "--instance", "bot2", "--machine-type", "e2-standard-8",
        "--disk-size-gb", "80", "--image-family", "debian-13",
    ])

    cmd = runner.commands[0]
    assert cmd[4] == "bot2"
    assert flag_value(cmd, "--machine-type") == "e2-standard-8"
    assert flag_value(cmd, "--boot-disk-size") == "80GB"
    assert flag_value(cmd, "--image-family") == "debian-13"


def test_install_docker_uses_ssh_with_project_and_zone(repo):
    _, _, runner = run_cli(repo, ["install-docker", "--apply"])

    cmd = runner.commands[0]
    assert cmd[:4] == ["gcloud", "compute", "ssh", "stockbot"]
    assert flag_value(cmd, "--project") == "my-proj"
    assert flag_value(cmd, "--zone") == "us-central1-a"
    assert "get.docker.com" in flag_value(cmd, "--command")


def test_copy_files_makes_the_directory_then_copies(repo):
    _, _, runner = run_cli(repo, ["copy-files", "--apply"])

    mkdir, clean, scp = runner.commands
    assert "mkdir -p /opt/stockbot" in flag_value(mkdir, "--command")
    assert scp[:4] == ["gcloud", "compute", "scp", "--recurse"]
    assert [Path(arg).name for arg in scp[4:7]] == ["Dockerfile", "compose.yaml", "src"]
    assert scp[7] == "stockbot:/opt/stockbot/"
    assert not any(arg.endswith(".env") for arg in scp)


def test_copy_files_removes_the_old_remote_directories_before_the_copy(repo):
    _, _, runner = run_cli(repo, ["copy-files", "--apply"])

    kinds = [cmd[2] for cmd in runner.commands]
    assert kinds == ["ssh", "ssh", "scp"]
    remote = flag_value(runner.commands[1], "--command")
    assert remote == "sudo rm -rf /opt/stockbot/src"


def test_copy_files_default_list_removes_src_ingest_and_deploy():
    args = gce_setup.build_parser().parse_args(["copy-files"] + BASE)

    remote = flag_value(gce_setup.copy_files(args)[1], "--command")

    assert remote == "sudo rm -rf /opt/stockbot/src /opt/stockbot/ingest /opt/stockbot/deploy"


def test_copy_files_never_removes_the_remote_data_or_env(tmp_path):
    names = ["sec_data", "chroma_db", ".env", "src", "..", "."]
    for name in names[:4]:
        (tmp_path / name).mkdir()
    args = gce_setup.build_parser().parse_args(
        ["copy-files"] + BASE + ["--repo-root", str(tmp_path), "--files"] + names)

    remote = flag_value(gce_setup.copy_files(args)[1], "--command")

    assert remote == "sudo rm -rf /opt/stockbot/src"


@pytest.mark.parametrize("name", ["sec_data", "chroma_db", ".env", "..", ".", "/etc", "src/../.."])
def test_copy_files_refuses_a_protected_or_outside_name(tmp_path, name):
    (tmp_path / "sec_data").mkdir()
    (tmp_path / "chroma_db").mkdir()
    (tmp_path / ".env").write_text("x")
    runner = GcloudRecorder()
    out = io.StringIO()

    code = gce_setup.main(
        ["copy-files", "--apply"] + BASE + ["--repo-root", str(tmp_path), "--files", name],
        runner=runner,
        out=out,
    )

    assert code != 0
    assert runner.commands == []
    assert "copy-files does not send" in out.getvalue()


def test_copy_files_does_not_send_cache_files(repo):
    runner = ScpRecorder()

    run_cli(repo, ["copy-files", "--apply"], runner=runner)

    assert "src/screener.py" in runner.sent
    assert not [name for name in runner.sent if "__pycache__" in name or ".pytest_cache" in name]
    assert not [name for name in runner.sent if name.endswith(".pyc")]


def test_copy_files_removes_the_local_staging_directory(repo):
    _, _, runner = run_cli(repo, ["copy-files", "--apply"])

    sources = [Path(arg) for arg in runner.commands[-1][4:7]]
    assert not any(source.exists() for source in sources)
    assert (repo / "src" / "screener.py").exists()


def test_copy_files_dry_run_makes_no_staging_directory(repo, monkeypatch):
    made = []
    monkeypatch.setattr(gce_setup.tempfile, "mkdtemp", lambda *a, **kw: made.append(1))

    code, output, _ = run_cli(repo, ["copy-files"])

    assert code == 0
    assert made == []
    assert "gcloud compute scp --recurse" in output


def test_default_files_exist_and_cover_the_docker_build():
    for name in gce_setup.DEFAULT_FILES:
        assert (REPO_ROOT / name).exists(), name
    assert "Makefile" not in gce_setup.DEFAULT_FILES
    needed = {"Dockerfile", "compose.yaml", ".dockerignore"}
    for line in (REPO_ROOT / "Dockerfile").read_text().splitlines():
        words = line.split()
        if words[:1] == ["COPY"] and not words[1].startswith("--from"):
            needed.update(word.rstrip("/") for word in words[1:-1])
    assert needed <= set(gce_setup.DEFAULT_FILES)


def test_copy_files_apply_stops_when_a_local_file_is_missing(repo):
    (repo / "compose.yaml").unlink()

    code, output, runner = run_cli(repo, ["copy-files", "--apply"])

    assert code != 0
    assert runner.commands == []
    assert "compose.yaml" in output


def test_copy_env_sets_mode_600_before_and_after_the_copy(repo):
    _, _, runner = run_cli(repo, ["copy-env", "--apply"])

    before, scp, after = runner.commands
    assert "install -m 600 /dev/null /opt/stockbot/.env" in flag_value(before, "--command")
    assert scp[:3] == ["gcloud", "compute", "scp"]
    assert scp[3:5] == [str(repo / ".env"), "stockbot:/opt/stockbot/.env"]
    assert "chmod 600 /opt/stockbot/.env" in flag_value(after, "--command")


@pytest.mark.parametrize("mode", [[], ["--apply"]])
def test_env_content_never_appears_in_output_or_commands(repo, mode):
    _, output, runner = run_cli(repo, ["all"] + mode)

    assert SECRET not in output
    for cmd in runner.commands:
        assert SECRET not in " ".join(cmd)


def test_install_cron_writes_the_reboot_entry(repo):
    _, _, runner = run_cli(repo, ["install-cron", "--apply"])

    remote = flag_value(runner.commands[0], "--command")
    assert "@reboot root python3 /opt/stockbot/deploy/boot_run.py" in remote
    assert "/etc/cron.d/stockbot" in remote


def test_there_is_no_pull_model_step_and_no_model_flag(repo):
    assert "pull-model" not in gce_setup.STEPS
    assert "pull-model" not in gce_setup.build_parser().format_help()
    with pytest.raises(SystemExit):
        run_cli(repo, ["pull-model"])
    with pytest.raises(SystemExit):
        run_cli(repo, ["create-vm", "--model", "gemma4:12b"])


def test_all_does_not_pull_the_model(repo):
    _, output, _ = run_cli(repo, ["all"])

    assert "ollama pull" not in output


def test_schedule_creates_and_attaches_the_monthly_start(repo):
    _, _, runner = run_cli(repo, ["schedule", "--apply"])

    create, attach = runner.commands
    assert create == [
        "gcloud", "compute", "resource-policies", "create", "instance-schedule",
        "stockbot-monthly-start",
        "--project", "my-proj",
        "--region", "us-central1",
        "--vm-start-schedule", "0 6 1 * *",
        "--timezone", "UTC",
    ]
    assert attach == [
        "gcloud", "compute", "instances", "add-resource-policies", "stockbot",
        "--project", "my-proj",
        "--zone", "us-central1-a",
        "--resource-policies", "stockbot-monthly-start",
    ]


def test_schedule_flags_change_cron_and_time_zone(repo):
    _, _, runner = run_cli(repo, [
        "schedule", "--apply", "--start-schedule", "30 5 * * 3", "--timezone", "America/Chicago",
    ])

    create = runner.commands[0]
    assert flag_value(create, "--vm-start-schedule") == "30 5 * * 3"
    assert flag_value(create, "--timezone") == "America/Chicago"


def test_stop_vm_stops_the_instance(repo):
    _, _, runner = run_cli(repo, ["stop-vm", "--apply"])

    assert runner.commands == [[
        "gcloud", "compute", "instances", "stop", "stockbot",
        "--project", "my-proj", "--zone", "us-central1-a",
    ]]


def test_all_runs_the_steps_in_order(repo):
    _, _, runner = run_cli(repo, ["all", "--apply"])

    firsts = [" ".join(cmd[1:4]) for cmd in runner.commands]
    assert firsts[0] == "compute instances create"
    assert firsts[-1] == "compute instances stop"
    kinds = [cmd[2] if cmd[2] in ("ssh", "scp") else cmd[3] for cmd in runner.commands]
    assert kinds.index("create") < kinds.index("scp") < kinds.index("add-resource-policies")


def test_apply_stops_at_the_first_failed_command(repo):
    runner = GcloudRecorder(fail_at=2)

    code, output, _ = run_cli(repo, ["all", "--apply"], runner=runner)

    assert code != 0
    assert len(runner.commands) == 2
    assert "failed" in output.lower()


def test_help_text_names_the_service_agent_permission():
    text = gce_setup.build_parser().format_help()

    assert "compute.instances.start" in text
    assert "service agent" in text.lower()
