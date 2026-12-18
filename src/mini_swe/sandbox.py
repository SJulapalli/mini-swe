"""OS-level sandboxes that confine agent commands to the working folder.

A sandbox wraps the command's argument list, so everything the command starts is confined
too. `create_sandbox` picks the backend and raises SandboxUnavailable instead of ever
returning something weaker than asked for.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol

# Well-known credential locations, relative to the home folder. mini-swe's own config folder
# is not one of them: only the loaded env file inside it is hidden.
CREDENTIAL_LOCATIONS = (
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".docker",
    ".terraform.d",
    ".config/gcloud",
    ".config/gh",
    ".config/op",
    ".netrc",
    ".git-credentials",
    ".config/git/credentials",
    ".npmrc",
    ".pypirc",
    ".cargo/credentials.toml",
    ".gem/credentials",
)


class SandboxUnavailable(Exception):
    """The sandbox cannot be used as requested. The message says why."""


class Sandbox(Protocol):
    cwd: str
    network: bool
    credentials: bool
    background_survives: bool  # do background processes outlive the command that started them?
    env: dict[str, str | None]  # variables to set for commands; None removes one

    def wrap(self, argv: list[str]) -> list[str]: ...

    def close(self) -> None: ...


def credential_paths(home: str | None = None) -> list[str]:
    """Real paths of the credential locations that exist, including under XDG_CONFIG_HOME."""
    home_path = Path(home or Path.home())
    candidates = [home_path / location for location in CREDENTIAL_LOCATIONS]
    if xdg := os.environ.get("XDG_CONFIG_HOME"):
        candidates += [
            Path(xdg) / location.removeprefix(".config/")
            for location in CREDENTIAL_LOCATIONS
            if location.startswith(".config/")
        ]
    return sorted({os.path.realpath(path) for path in candidates if path.exists()})


def _contains(parent: str, child: str) -> bool:
    return os.path.commonpath([parent, child]) == parent


class _BaseSandbox:
    background_survives = True

    def __init__(self, cwd: str, network: bool, credentials: bool, env_file: str | None):
        self.cwd = os.path.realpath(cwd)
        self.network = network
        self.credentials = credentials
        self.credential_paths = credential_paths()
        # Only a regular file can be hidden; /dev/null as an env file has nothing to hide.
        is_file = env_file is not None and os.path.isfile(env_file)
        self.env_file = os.path.realpath(env_file) if is_file else None
        git_dir = os.path.join(self.cwd, ".git")
        self.git_dir = git_dir if os.path.isdir(git_dir) and not os.path.islink(git_dir) else None
        self.ssh_agent = os.environ.get("SSH_AUTH_SOCK") if credentials else None

        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="msw-"))
        cache = os.path.join(self.tmp, "cache")
        self.env: dict[str, str | None] = {
            "TMPDIR": self.tmp,
            # The default cache locations are not writable.
            "XDG_CACHE_HOME": cache,
            "PIP_CACHE_DIR": os.path.join(cache, "pip"),
            "UV_CACHE_DIR": os.path.join(cache, "uv"),
            "npm_config_cache": os.path.join(cache, "npm"),
            "GOCACHE": os.path.join(cache, "go-build"),
            # Fail at once instead of waiting for a password nobody can type.
            "GIT_TERMINAL_PROMPT": "0",
        }
        if not credentials:
            self.env |= {"SSH_AUTH_SOCK": None, "GIT_ASKPASS": None, "SSH_ASKPASS": None}

    def close(self) -> None:
        """Delete the private temp folder, including folders a tool made read-only."""
        for root, dirs, _ in os.walk(self.tmp):
            for name in dirs:
                path = os.path.join(root, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o700)
        shutil.rmtree(self.tmp, ignore_errors=True)


# Starts from "allow" and takes things away, so ordinary toolchains keep working. The last
# matching rule wins. Paths arrive as -D parameters and are never pasted into the text.
_SEATBELT_BASE = """\
(version 1)
(allow default)

(deny file-write*)
(allow file-write*
  (subpath (param "CWD")) (subpath (param "TMP")) (subpath "/dev/fd")
  (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (literal "/dev/dtracehelper"))

; No reaching host processes, or asking one to act on the command's behalf.
(deny signal)
(allow signal (target same-sandbox))
(deny appleevent-send)
(deny job-creation)
(deny lsopen)
(deny user-preference-write)
(deny mach-lookup (global-name "com.apple.pasteboard.1"))
"""

_SEATBELT_SOCKETS = """
(deny network-outbound (remote unix-socket))
(allow network-outbound
  (remote unix-socket (subpath (param "CWD"))) (remote unix-socket (subpath (param "TMP"))))
(allow network-bind network-inbound
  (local unix-socket (subpath (param "CWD"))) (local unix-socket (subpath (param "TMP"))))
"""

_SEATBELT_KEYCHAIN = """
(deny mach-lookup
  (global-name "com.apple.SecurityServer") (global-name "com.apple.secd")
  (global-name "com.apple.securityd") (global-name "com.apple.securityd.xpc"))
(deny file-read* file-write* (subpath (param "KEYCHAINS")))
"""

_SEATBELT_GIT = """
(deny file-write*
  (subpath (param "GIT_HOOKS")) (literal (param "GIT_CONFIG")) (literal (param "GIT_COMMONDIR")))
(deny file-write-unlink (literal (param "GIT")))
"""


class SeatbeltSandbox(_BaseSandbox):
    """macOS: `sandbox-exec` with a generated profile."""

    EXECUTABLE = "/usr/bin/sandbox-exec"

    def __init__(self, cwd: str, network: bool, credentials: bool, env_file: str | None):
        if not os.path.exists(self.EXECUTABLE):
            raise SandboxUnavailable(f"{self.EXECUTABLE} was not found")
        super().__init__(cwd, network, credentials, env_file)
        self.params = {"CWD": self.cwd, "TMP": self.tmp}
        self.profile = self._build_profile()

    def _param(self, name: str, value: str) -> str:
        self.params[name] = value
        return f'(param "{name}")'

    def _build_profile(self) -> str:
        rules = [_SEATBELT_BASE]
        if not self.network:
            rules.append("(deny network*)")
        rules.append(_SEATBELT_SOCKETS)
        if self.network:
            rules.append('(allow network-outbound (literal "/private/var/run/mDNSResponder"))')
        if self.ssh_agent:
            agent = self._param("SSH_AGENT", os.path.realpath(self.ssh_agent))
            rules.append(f"(allow network-outbound (remote unix-socket (literal {agent})))")

        if not self.credentials:
            self._param("KEYCHAINS", os.path.realpath(Path.home() / "Library/Keychains"))
            rules.append(_SEATBELT_KEYCHAIN)
        blocked = "file-write*" if self.credentials else "file-read* file-write*"
        for i, path in enumerate(self.credential_paths):
            rules.append(f"(deny {blocked} (subpath {self._param(f'CREDENTIAL_{i}', path)}))")
        if self.env_file:
            env_file = self._param("ENV_FILE", self.env_file)
            rules.append(f"(deny file-read* file-write* (literal {env_file}))")

        if self.git_dir:
            self.params |= {
                "GIT": self.git_dir,
                "GIT_HOOKS": os.path.join(self.git_dir, "hooks"),
                "GIT_CONFIG": os.path.join(self.git_dir, "config"),
                # Points git at another folder's config and hooks.
                "GIT_COMMONDIR": os.path.join(self.git_dir, "commondir"),
            }
            rules.append(_SEATBELT_GIT)
        return "\n".join(rules)

    def wrap(self, argv: list[str]) -> list[str]:
        params = [arg for name, value in self.params.items() for arg in ("-D", f"{name}={value}")]
        return [self.EXECUTABLE, *params, "-p", self.profile, *argv]


class BubblewrapSandbox(_BaseSandbox):
    """Linux: `bwrap`, showing the command a read-only host with a few writable folders."""

    background_survives = False  # they end with the command's PID namespace

    def __init__(self, cwd: str, network: bool, credentials: bool, env_file: str | None):
        executable = shutil.which("bwrap")
        if executable is None:
            raise SandboxUnavailable("`bwrap` was not found; install the bubblewrap package")
        self.executable = executable
        super().__init__(cwd, network, credentials, env_file)

    def wrap(self, argv: list[str]) -> list[str]:
        # Later mounts cover earlier ones, so the order matters: hide the host's /tmp and /run,
        # then add the writable folders (which may be under /tmp), then protect what is in them.
        args = ["--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        args += ["--tmpfs", "/tmp", "--tmpfs", "/run"]
        args += ["--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve"]  # DNS
        if self.ssh_agent:
            agent = os.path.realpath(self.ssh_agent)
            args += ["--ro-bind-try", agent, agent]
        for path in (self.cwd, self.tmp):
            args += ["--bind", path, path]
        if self.git_dir:
            args += ["--bind", self.git_dir, self.git_dir]  # a mount point can't be renamed
            hooks, config = (os.path.join(self.git_dir, name) for name in ("hooks", "config"))
            args += ["--ro-bind", hooks, hooks] if os.path.isdir(hooks) else ["--tmpfs", hooks]
            args += ["--ro-bind-try", config, config]
        for path in self.credential_paths:
            if self.credentials:
                args += ["--ro-bind", path, path]
            elif os.path.isdir(path):
                args += ["--tmpfs", path]
            else:
                args += ["--ro-bind", "/dev/null", path]
        if self.env_file:
            args += ["--ro-bind", "/dev/null", self.env_file]
        args += ["--unshare-pid", "--unshare-ipc", "--die-with-parent"]
        if not self.network:
            args.append("--unshare-net")
        return [self.executable, *args, "--chdir", self.cwd, "--", *argv]


def create_sandbox(
    cwd: str, network: bool = True, credentials: bool = False, env_file: str | None = None
) -> Sandbox:
    """Return a working sandbox for this platform, or raise SandboxUnavailable."""
    real_cwd = os.path.realpath(cwd)
    home = os.path.realpath(Path.home())
    if _contains(real_cwd, home):
        raise SandboxUnavailable(
            f"the working folder {real_cwd} includes your whole home folder; "
            "choose a project folder with --cwd"
        )
    for path in credential_paths():
        if _contains(path, real_cwd):
            raise SandboxUnavailable(f"the working folder is inside a credential location, {path}")

    if sys.platform == "darwin":
        backend: type[SeatbeltSandbox] | type[BubblewrapSandbox] = SeatbeltSandbox
    elif sys.platform.startswith("linux"):
        backend = BubblewrapSandbox
    else:
        raise SandboxUnavailable(f"no sandbox is available for this platform ({sys.platform})")

    sandbox = backend(cwd, network, credentials, env_file)
    try:
        _check(sandbox)
    except BaseException:
        sandbox.close()
        raise
    return sandbox


def _check(sandbox: Sandbox) -> None:
    """Run a trivial command, to catch e.g. disabled user namespaces or a nested sandbox."""
    try:
        done = subprocess.run(
            sandbox.wrap(["/bin/bash", "-c", "true"]),
            cwd=sandbox.cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SandboxUnavailable(f"the sandbox could not start: {e}") from None
    if done.returncode != 0:
        detail = done.stdout.strip() or f"exit code {done.returncode}"
        raise SandboxUnavailable(f"the sandbox could not start: {detail}")
