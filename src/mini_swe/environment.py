"""Stateless command execution: every command runs in a fresh bash subprocess."""

from __future__ import annotations

import os
import signal
import subprocess
from typing import Mapping, Protocol, TypedDict

from mini_swe.sandbox import Sandbox

# Added to the inherited environment so commands never block on a pager or redraw progress bars.
NONINTERACTIVE_ENV = {
    "PAGER": "cat",
    "MANPAGER": "cat",
    "LESS": "-R",
    "PIP_PROGRESS_BAR": "off",
    "TQDM_DISABLE": "1",
}

REDACTED = "[REDACTED]"
# Shorter values ("7", "true") would corrupt unrelated output; MINI_SWE_* are settings, not secrets.
SECRET_MIN_LENGTH = 8
SETTINGS_PREFIX = "MINI_SWE_"


class ExecutionTimeoutError(Exception):
    """A command ran longer than the timeout and was killed (non-terminating)."""

    def __init__(self, output: str, timeout: float):
        super().__init__(f"Command timed out after {timeout} seconds")
        self.output = output
        self.timeout = timeout


class ExecutionResult(TypedDict):
    output: str
    returncode: int


class Environment(Protocol):
    cwd: str
    sandbox: Sandbox | None

    def execute(self, command: str) -> ExecutionResult: ...


class LocalEnvironment:
    """Runs each command in a new `bash` process on the host, in `cwd`.

    `hidden_env` holds the values loaded from mini-swe's env file: those variables are
    removed from every command's environment, and their secret values are redacted from
    command output, so they never reach the model, the history, or the saved run.

    Without a `sandbox`, commands have the user's full permissions. The CLI passes one by
    default; code that builds this class directly has to do the same.
    """

    def __init__(
        self,
        cwd: str | None = None,
        timeout: float = 60,
        hidden_env: Mapping[str, str] | None = None,
        sandbox: Sandbox | None = None,
    ):
        self.cwd = os.path.abspath(cwd or os.getcwd())
        self.timeout = timeout
        self.sandbox = sandbox
        hidden_env = hidden_env or {}
        self.hidden_keys = frozenset(hidden_env)
        # Longest first, so a secret containing another secret is replaced whole.
        self.secrets = sorted(
            {
                value
                for key, value in hidden_env.items()
                if len(value) >= SECRET_MIN_LENGTH and not key.startswith(SETTINGS_PREFIX)
            },
            key=len,
            reverse=True,
        )

    def redact(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, REDACTED)
        return text

    def execute(self, command: str) -> ExecutionResult:
        # PWD makes `pwd` report cwd as given rather than with symlinks resolved.
        env = os.environ | NONINTERACTIVE_ENV | {"PWD": self.cwd}
        env = {k: v for k, v in env.items() if k not in self.hidden_keys}
        argv = ["/bin/bash", "-c", command]
        if self.sandbox:
            env = {k: v for k, v in (env | self.sandbox.env).items() if v is not None}
            argv = self.sandbox.wrap(argv)
        proc = subprocess.Popen(
            argv,
            cwd=self.cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            # Own process group, so a timeout kills background children too, not just bash.
            start_new_session=True,
        )
        try:
            output, _ = proc.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            _kill_group(proc.pid)
            try:
                output, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:  # a child escaped the group and holds the pipe
                output = ""
            raise ExecutionTimeoutError(self.redact(output or ""), self.timeout) from None
        return {"output": self.redact(output), "returncode": proc.returncode}


def _kill_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def truncate_output(text: str, limit: int = 10_000) -> str:
    """Keep the head and tail of long output, with a notice in between."""
    if limit <= 0 or len(text) <= limit:
        return text
    half = limit // 2
    elided = len(text) - 2 * half
    return (
        f"{text[:half]}\n\n"
        f"[... {elided} characters elided. The output was too long; use head, tail, grep, "
        f"or sed -n to view a narrower part ...]\n\n"
        f"{text[-half:]}"
    )
