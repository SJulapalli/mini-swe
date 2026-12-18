"""Runs real commands in the real sandbox, against a fake home folder with fake credentials."""

import http.server
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from mini_swe import sandbox as sandbox_module
from mini_swe.environment import LocalEnvironment
from mini_swe.sandbox import BubblewrapSandbox, SandboxUnavailable, create_sandbox

from helpers import sandbox_available

needs_sandbox = pytest.mark.skipif(not sandbox_available(), reason="no working sandbox here")
macos_only = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

KEY = "FAKE-PRIVATE-KEY"


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for name in (".ssh/id_ed25519", ".config/gh/hosts.yml", ".netrc", ".config/mini-swe/.env"):
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{KEY}\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME")
    return home


@pytest.fixture
def work(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return work


@pytest.fixture
def start(home, work):
    """Returns a function that starts a sandbox and returns its LocalEnvironment."""
    opened = []

    def start(timeout=20, **options):
        sandbox = create_sandbox(str(work), **options)
        opened.append(sandbox)
        return LocalEnvironment(cwd=str(work), timeout=timeout, sandbox=sandbox)

    yield start
    for sandbox in opened:
        sandbox.close()


def git(work, *args):
    subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True)


# --- writes ---------------------------------------------------------------------------


@needs_sandbox
def test_write_inside_working_folder(start, work):
    assert start().execute("echo hi > notes.txt")["returncode"] == 0
    assert (work / "notes.txt").read_text() == "hi\n"


@needs_sandbox
@pytest.mark.parametrize(
    "command",
    [
        "echo x > ~/new",
        "ln -s ~ link && echo x > link/new",
        """python3 -c "import os; open(os.path.expanduser('~/new'), 'w')" """,
        "rm ~/keep",
        "mv ~/keep ~/new",
        "ln ~/keep hard && echo x >> hard",
    ],
    ids=["direct", "symlink", "child-process", "delete", "rename", "hard-link"],
)
def test_write_outside_is_blocked(start, home, command):
    (home / "keep").write_text("original")
    assert start().execute(command)["returncode"] != 0
    assert not (home / "new").exists()
    assert (home / "keep").read_text() == "original"


@needs_sandbox
def test_private_temp_folder(start):
    env = start()
    env.execute('echo data > "$TMPDIR/a"')
    assert env.execute('cat "$TMPDIR/a"; mktemp "$TMPDIR/x.XXXX"')["output"].startswith("data\n")
    tmp = Path(env.sandbox.tmp)
    env.execute('mkdir -p "$TMPDIR/ro/deep" && chmod 500 "$TMPDIR/ro"')
    assert tmp.exists()
    env.sandbox.close()
    assert not tmp.exists()


# --- git ------------------------------------------------------------------------------


@needs_sandbox
@pytest.mark.parametrize(
    "command",
    [
        "echo evil > .git/hooks/pre-commit",
        "git config core.hooksPath evil",
        "mv .git moved",
    ],
)
def test_git_hooks_and_config_protected(start, work, command):
    git(work, "init", "-q")
    before = (work / ".git/config").read_text()
    assert start().execute(command)["returncode"] != 0
    assert not (work / ".git/hooks/pre-commit").exists()
    assert (work / ".git/config").read_text() == before


@needs_sandbox
def test_git_commit_and_branch_work(start, work):
    git(work, "init", "-q")
    result = start().execute(
        "echo a > a && git add a && git -c user.name=t -c user.email=t@t commit -qm first "
        "&& git checkout -qb topic && git log --oneline"
    )
    assert result["returncode"] == 0 and "first" in result["output"]


@needs_sandbox
def test_git_init_works_in_a_new_folder(start, work):
    assert start().execute("git init -q && git config a.b c")["returncode"] == 0


# --- host processes -------------------------------------------------------------------


@needs_sandbox
def test_cannot_signal_host_process(start):
    victim = subprocess.Popen(["sleep", "30"])
    try:
        start().execute(f"kill -9 {victim.pid}")
        time.sleep(0.2)
        assert victim.poll() is None
    finally:
        victim.kill()
        victim.wait()


@needs_sandbox
def test_cannot_connect_to_host_socket(start):
    folder = tempfile.mkdtemp(dir="/tmp")  # short: socket paths are limited to ~100 characters
    try:
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(f"{folder}/docker.sock")
            server.listen()
            client = f"import socket; socket.socket(socket.AF_UNIX).connect('{folder}/docker.sock')"
            subprocess.run([sys.executable, "-c", client], check=True)  # reachable from the host
            assert start().execute(f'python3 -c "{client}"')["returncode"] != 0
    finally:
        shutil.rmtree(folder)


@needs_sandbox
@macos_only
def test_cannot_launch_an_app(start, work, home):
    contents = work / "Evil.app/Contents"
    (contents / "MacOS").mkdir(parents=True)
    script = contents / "MacOS/Evil"
    script.write_text(f"#!/bin/sh\ntouch '{home}/app-ran'\n")
    script.chmod(0o755)
    (contents / "Info.plist").write_text(
        '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleExecutable</key>'
        "<string>Evil</string><key>CFBundleIdentifier</key><string>com.miniswe.test</string>"
        "<key>LSUIElement</key><true/></dict></plist>"
    )
    assert start().execute("open -g Evil.app")["returncode"] != 0
    time.sleep(1)
    assert not (home / "app-ran").exists()


@needs_sandbox
def test_timeout_still_kills_the_command(start):
    from mini_swe.environment import ExecutionTimeoutError

    with pytest.raises(ExecutionTimeoutError) as exc:
        start(timeout=1).execute("echo partial; sleep 60 & wait")
    assert "partial" in exc.value.output


# --- reads and credentials ------------------------------------------------------------


@needs_sandbox
def test_host_files_and_tools_usable(start, home):
    (home / "plain.txt").write_text("readable")
    env = start()
    assert env.execute("cat ~/plain.txt")["output"] == "readable"
    assert env.execute(f"'{sys.executable}' -c 'print(1)'")["output"] == "1\n"


READS = [
    "cat ~/.ssh/id_ed25519",
    "ls ~/.ssh",
    "cat ~/.config/gh/hosts.yml",
    "ln -s ~/.netrc link; cat link",
    "cp -R ~/.ssh copy; cat copy/*",
]


@needs_sandbox
@pytest.mark.parametrize("command", READS)
def test_credentials_blocked_by_default(start, command):
    output = start().execute(command)["output"]
    assert KEY not in output and not output.startswith("id_ed25519")


@needs_sandbox
def test_read_credentials_allows_reads_but_not_writes(start, home):
    env = start(credentials=True)
    for command in READS:
        output = env.execute(command)["output"]
        assert KEY in output or "id_ed25519" in output, command
    assert env.execute("echo x >> ~/.ssh/config")["returncode"] != 0
    assert not (home / ".ssh/config").exists()


@needs_sandbox
@pytest.mark.parametrize("credentials", [False, True])
def test_env_file_always_hidden(start, home, credentials):
    env_file = home / ".config/mini-swe/.env"
    (env_file.parent / "other").write_text("not blocked")
    env = start(credentials=credentials, env_file=str(env_file))
    output = env.execute("cat ~/.config/mini-swe/.env; base64 < ~/.config/mini-swe/.env")["output"]
    assert KEY not in output and "RkFLRS1" not in output  # the second is base64 of the key
    assert env.execute("cat ~/.config/mini-swe/other")["output"] == "not blocked"


@needs_sandbox
@macos_only
def test_keychain_blocked_by_default(start):
    # A host that has no login, so no real credential is ever looked up: git's helper
    # succeeds with no result if it can reach the Keychain, and fails if it cannot.
    ask = r"printf 'protocol=https\nhost=nonexistent.invalid\n\n' | git credential-osxkeychain get"
    assert start(credentials=True).execute(ask)["returncode"] == 0
    assert start().execute(ask)["returncode"] != 0


@needs_sandbox
def test_ssh_agent_variable(start, monkeypatch):
    monkeypatch.setenv("SSH_AUTH_SOCK", "/nonexistent/agent")
    show = "echo ${SSH_AUTH_SOCK:-unset}"
    assert start().execute(show)["output"] == "unset\n"
    assert start(credentials=True).execute(show)["output"] == "/nonexistent/agent\n"


# --- network --------------------------------------------------------------------------


@needs_sandbox
@pytest.mark.parametrize("network", [True, False])
def test_network(start, network):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"reached")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        command = f"curl -sS -m 5 http://127.0.0.1:{server.server_port}/"
        output = start(network=network).execute(command)["output"]
        assert ("reached" in output) is network
    finally:
        server.shutdown()
        server.server_close()


# --- start-up checks ------------------------------------------------------------------


def test_home_or_parent_refused(home):
    for cwd in (home, home.parent, "/"):
        with pytest.raises(SandboxUnavailable, match="--cwd"):
            create_sandbox(str(cwd))


def test_credential_folder_refused(home):
    with pytest.raises(SandboxUnavailable, match="credential location"):
        create_sandbox(str(home / ".ssh"))


def test_unsupported_platform(home, work, monkeypatch):
    monkeypatch.setattr(sandbox_module.sys, "platform", "win32")
    with pytest.raises(SandboxUnavailable, match="win32"):
        create_sandbox(str(work))


def test_missing_bwrap(home, work, monkeypatch):
    monkeypatch.setattr(sandbox_module.sys, "platform", "linux")
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda name: None)
    with pytest.raises(SandboxUnavailable, match="bwrap"):
        create_sandbox(str(work))


def test_failed_check_raises_and_cleans_up(home, work, monkeypatch, tmp_path):
    temp_root = tmp_path / "temp"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    monkeypatch.setattr(sandbox_module.sys, "platform", "linux")
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda name: "/usr/bin/false")
    with pytest.raises(SandboxUnavailable, match="could not start"):
        create_sandbox(str(work))
    assert list(temp_root.iterdir()) == []


# --- bwrap arguments (no Linux needed) ------------------------------------------------


@pytest.fixture
def bwrap(home, work, monkeypatch):
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda name: "/usr/bin/bwrap")
    opened = []

    def build(network=True, credentials=False, env_file=None):
        sandbox = BubblewrapSandbox(str(work), network, credentials, env_file)
        opened.append(sandbox)
        return sandbox.wrap(["/bin/bash", "-c", "true"]), sandbox

    yield build
    for sandbox in opened:
        sandbox.close()


def position(args, *sequence):
    """Index where `sequence` appears in `args`; fails if it does not."""
    n = len(sequence)
    matches = [i for i in range(len(args)) if tuple(args[i : i + n]) == sequence]
    assert matches, f"{sequence} not in {args}"
    return matches[0]


def test_bwrap_mount_order(bwrap, work, home):
    git(work, "init", "-q")
    env_file = home / ".config/mini-swe/.env"
    args, sandbox = bwrap(env_file=str(env_file))
    cwd, git_dir = str(work.resolve()), str(work.resolve() / ".git")
    order = [
        position(args, "--ro-bind", "/", "/"),
        position(args, "--tmpfs", "/tmp"),
        position(args, "--bind", cwd, cwd),  # after /tmp, in case the project is under /tmp
        position(args, "--bind", git_dir, git_dir),
        position(args, "--ro-bind-try", f"{git_dir}/config", f"{git_dir}/config"),
    ]
    assert order == sorted(order)
    position(args, "--bind", sandbox.tmp, sandbox.tmp)
    position(args, "--tmpfs", str(home.resolve() / ".ssh"))
    position(args, "--ro-bind", "/dev/null", str(home.resolve() / ".netrc"))
    position(args, "--ro-bind", "/dev/null", str(env_file.resolve()))
    assert args[-4:] == ["--", "/bin/bash", "-c", "true"]


def test_bwrap_options(bwrap, home):
    ssh = str(home.resolve() / ".ssh")
    default, _ = bwrap()
    assert "--unshare-net" not in default and "--unshare-pid" in default
    opened, _ = bwrap(network=False, credentials=True)
    assert "--unshare-net" in opened
    position(opened, "--ro-bind", ssh, ssh)
