"""Argument, exit status, and interrupt tests for the dev-loop scripts."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

SCRIPTS = Path(__file__).parents[2] / "scripts"
NAMES = ["setup", "fix", "lint", "develop", "init-config"]
SIGNALS = [
    pytest.param(
        signal.SIGINT,
        marks=pytest.mark.skipif(
            signal.getsignal(signal.SIGINT) is signal.SIG_IGN,
            reason="the script keeps a SIGINT it inherits as ignored, as a background job's is",
        ),
    ),
    signal.SIGTERM,
]

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows cannot deliver SIGINT or SIGTERM to a script",
)

# Each stub stands in for a tool the run reaches before the go2rtc download.
# The uv stub seeds the .venv the script activates, and the git stub reports no checkout.
# So the pre-commit and aiopurpleair steps skip.
# The markdownlint-cli2 stub reports its pinned version, so its install skips too.
# The go2rtc stub reports an old version, so the run starts the download.
# The npm stub keeps a pin bump from reaching the host's real npm.
# The curl stub records its process ID and blocks, holding the run inside the download snippet until it is stopped.
STUBS = {
    "uv": '#!/bin/sh\necho "$*" >> "$STUB_UV_LOG"\nif [ "$1" = venv ]; then mkdir -p .venv/bin && : > .venv/bin/activate; fi\n',
    "python": '#!/bin/sh\ncase "$*" in *package_constraints*) echo constraints.txt ;; esac\n',
    "git": "#!/bin/sh\necho 'fatal: not a git repository' >&2\nexit 128\n",
    "markdownlint-cli2": "#!/bin/sh\necho 'markdownlint-cli2 v0.22.1'\n",
    "npm": "#!/bin/sh\nexit 0\n",
    "go2rtc": "#!/bin/sh\necho 'go2rtc version 0.0.0'\n",
    "curl": '#!/bin/sh\necho $$ > "$CURL_PID_FILE"\nexec sleep 60\n',
}


def _alive(pid: int) -> bool:
    """Return whether a process with this ID still exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_for_file(path: Path, timeout: float) -> str:
    """Return the file's content once a writer has filled it, or fail at the timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file() and (text := path.read_text().strip()):
            return text
        time.sleep(0.05)
    pytest.fail(f"{path.name} was not written within {timeout} seconds")


@pytest.mark.parametrize("signum", SIGNALS)
def test_setup_interrupted_stops_its_download_and_dies_by_the_signal(
    tmp_path: Path, signum: signal.Signals
) -> None:
    """A signal mid-download stops the curl child, prints one line with no traceback, and re-raises."""
    checkout = _copy_script(tmp_path, "setup")
    curl_pid_file = tmp_path / "curl.pid"
    env = {
        **_stub_env(tmp_path, STUBS, extra_path=[Path(sys.executable).parent]),
        "CURL_PID_FILE": str(curl_pid_file),
        "STUB_UV_LOG": str(tmp_path / "uv.log"),
    }
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts" / "setup")],
        cwd=_outside(tmp_path),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    curl_pid = 0
    try:
        curl_pid = int(_wait_for_file(curl_pid_file, timeout=30))
        process.send_signal(signum)
        _, stderr = process.communicate(timeout=10)
        curl_survived = _alive(curl_pid)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if curl_pid and _alive(curl_pid):
            os.kill(curl_pid, signal.SIGKILL)

    assert process.returncode == -signum
    assert stderr.splitlines()[-1:] == [f"scripts/setup: interrupted by {signum.name}"]
    assert "Traceback" not in stderr
    assert not curl_survived
    uv_calls = (tmp_path / "uv.log").read_text().splitlines()
    assert "pip uninstall pytest-homeassistant-custom-component" in uv_calls
    assert (
        "pip install --constraint constraints.txt --requirement requirements.txt"
        " --requirement requirements-test.txt"
    ) in uv_calls


def _copy_script(tmp_path: Path, name: str) -> Path:
    """Copy one script into a scratch checkout, so a run can never touch this one."""
    checkout = tmp_path / "checkout"
    (checkout / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCRIPTS / name, checkout / "scripts" / name)
    return checkout


# These are the tools that change the host or the tree, and each is a stub in every run.
GUARDED = [
    "curl",
    "git",
    "hass",
    "mypy",
    "npm",
    "pre-commit",
    "pyright",
    "ruff",
    "sudo",
    "uv",
]


def _outside(tmp_path: Path) -> Path:
    """Return the directory every script starts in.

    It holds no .venv to source and no tree to rewrite, should a script lose its own cd.
    """
    directory = tmp_path / "outside"
    directory.mkdir(exist_ok=True)
    return directory


def _stub_env(
    tmp_path: Path, stubs: dict[str, str], extra_path: list[Path] | None = None
) -> dict[str, str]:
    """Return an environment whose PATH finds the stubs ahead of the system tools.

    Each guarded tool fails at once and logs its call, unless the test gives its own stub.
    """
    directory = tmp_path / "stubs"
    directory.mkdir()
    guards = {
        name: f'#!/bin/sh\necho "{name} $*" >> "$STUB_CALL_LOG"\nexit 1\n'
        for name in GUARDED
    }
    for name, body in {**guards, **stubs}.items():
        stub = directory / name
        stub.write_text(body)
        stub.chmod(0o755)
    path = os.pathsep.join(
        [str(directory), *map(str, extra_path or []), "/usr/bin", "/bin"]
    )
    return {
        **os.environ,
        "PATH": path,
        "STUB_CALL_LOG": str(tmp_path / "calls.log"),
    }


def _run(
    script: Path, *args: str, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run a script to completion."""
    return subprocess.run(
        ["bash", str(script), *args],
        cwd=_outside(script.parents[2]),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_names_the_refusal_status_and_changes_nothing(
    tmp_path: Path, name: str, flag: str
) -> None:
    """Help opens on the usage line, names status 64, and writes nothing."""
    checkout = _copy_script(tmp_path, name)

    result = _run(checkout / "scripts" / name, flag, env=_stub_env(tmp_path, {}))

    assert result.returncode == 0
    assert result.stdout.startswith(f"Usage: scripts/{name} ")
    assert "Exit status 64 means a refused argument" in result.stdout
    assert sorted(path.name for path in checkout.iterdir()) == ["scripts"]
    assert not (tmp_path / "calls.log").exists()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("args", [["--bogus"], ["--help", "extra"]])
def test_refused_argument_exits_64_and_changes_nothing(
    tmp_path: Path, name: str, args: list[str]
) -> None:
    """A refusal names the arguments, exits 64, and writes nothing."""
    checkout = _copy_script(tmp_path, name)

    result = _run(checkout / "scripts" / name, *args, env=_stub_env(tmp_path, {}))

    assert result.returncode == 64
    assert f"Unrecognized arguments: {' '.join(args)}" in result.stderr
    assert sorted(path.name for path in checkout.iterdir()) == ["scripts"]
    assert not (tmp_path / "calls.log").exists()


@pytest.mark.parametrize(
    ("name", "command"),
    [("setup", "uv"), ("fix", "ruff"), ("lint", "ruff"), ("init-config", "mkdir")],
)
def test_command_exiting_64_is_not_reported_as_a_refusal(
    tmp_path: Path, name: str, command: str
) -> None:
    """A failed command's own 64 becomes 1."""
    checkout = _copy_script(tmp_path, name)
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / ".venv" / "bin" / "activate").touch()
    env = _stub_env(tmp_path, {command: "#!/bin/sh\nexit 64\n"})

    result = _run(checkout / "scripts" / name, env=env)

    assert result.returncode == 1


def _develop_checkout(tmp_path: Path, init_config: str) -> Path:
    """Copy develop beside an empty .venv and the given scripts/init-config."""
    checkout = _copy_script(tmp_path, "develop")
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / ".venv" / "bin" / "activate").touch()
    stub = checkout / "scripts" / "init-config"
    stub.write_text(init_config)
    stub.chmod(0o755)
    return checkout


def test_develop_step_exiting_64_is_not_reported_as_a_refusal(tmp_path: Path) -> None:
    """A failed step's own 64 becomes 1, and Home Assistant does not start."""
    checkout = _develop_checkout(tmp_path, "#!/bin/sh\nexit 64\n")

    result = _run(checkout / "scripts" / "develop", env=_stub_env(tmp_path, {}))

    assert result.returncode == 1
    assert not (tmp_path / "calls.log").exists()


def test_develop_becomes_home_assistant(tmp_path: Path) -> None:
    """Home Assistant takes over the script's own process, so a signal reaches it directly."""
    checkout = _develop_checkout(tmp_path, "#!/bin/sh\nexit 0\n")
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts" / "develop")],
        cwd=_outside(tmp_path),
        env=_stub_env(tmp_path, {"hass": '#!/bin/sh\necho "$$ $*"\n'}),
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, _ = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == 0
    assert stdout == f"{process.pid} --config {checkout}/config --debug --skip-pip\n"


def test_init_config_seeds_the_config_and_leaves_no_staged_file(tmp_path: Path) -> None:
    """A full run leaves only the finished configuration."""
    checkout = _copy_script(tmp_path, "init-config")

    result = _run(checkout / "scripts" / "init-config", env=_stub_env(tmp_path, {}))

    assert result.returncode == 0
    config = checkout / "config"
    assert [path.name for path in config.iterdir()] == ["configuration.yaml"]
    assert (
        "custom_components.ptr727_purpleair: debug"
        in (config / "configuration.yaml").read_text()
    )


# Each stub records its process ID and blocks, holding the script mid-run until the signal arrives.
BLOCK = '#!/bin/sh\necho $$ > "$STUB_PID_FILE"\nexec sleep 60\n'


@pytest.mark.parametrize("signum", SIGNALS)
@pytest.mark.parametrize(
    ("name", "command"),
    [("fix", "ruff"), ("lint", "ruff"), ("init-config", "mv")],
)
def test_interrupted_foreground_script_dies_by_the_signal(
    tmp_path: Path, name: str, command: str, signum: signal.Signals
) -> None:
    """A signal to the process group, as Ctrl-C sends, ends the script with one line naming it."""
    checkout = _copy_script(tmp_path, name)
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / ".venv" / "bin" / "activate").touch()
    pid_file = tmp_path / "stub.pid"
    env = {
        **_stub_env(tmp_path, {command: BLOCK}),
        "STUB_PID_FILE": str(pid_file),
    }
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts" / name)],
        cwd=_outside(tmp_path),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _wait_for_file(pid_file, timeout=30)
        os.killpg(process.pid, signum)
        _, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode == -signum
    assert stderr.splitlines()[-1:] == [f"scripts/{name}: interrupted by {signum.name}"]
    assert not list(checkout.glob("config/*"))


@pytest.mark.parametrize("stubborn", ["python3", "curl"])
def test_setup_kills_a_download_child_that_ignores_sigterm(
    tmp_path: Path, stubborn: str
) -> None:
    """A stage of the download ignoring SIGTERM is killed at its bound, and a second signal changes nothing."""
    checkout = _copy_script(tmp_path, "setup")
    pid_file = tmp_path / "stub.pid"
    env = {
        **_stub_env(
            tmp_path,
            {
                **STUBS,
                stubborn: '#!/bin/sh\ntrap "" TERM\necho $$ > "$STUB_PID_FILE"\nexec sleep 60\n',
            },
            extra_path=[Path(sys.executable).parent],
        ),
        "STUB_PID_FILE": str(pid_file),
        "STUB_UV_LOG": str(tmp_path / "uv.log"),
    }
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts" / "setup")],
        cwd=_outside(tmp_path),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stub_pid = int(_wait_for_file(pid_file, timeout=30))
        os.killpg(process.pid, signal.SIGTERM)
        time.sleep(0.5)
        process.send_signal(signal.SIGINT)
        _, stderr = process.communicate(timeout=30)
        stub_survived = _alive(stub_pid)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    assert process.returncode == -signal.SIGTERM
    assert stderr.splitlines()[-1:] == ["scripts/setup: interrupted by SIGTERM"]
    assert not stub_survived
