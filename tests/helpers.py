"""Test doubles shared across the suite."""

from __future__ import annotations

import tempfile

from mini_swe.sandbox import SandboxUnavailable, create_sandbox

MARKER = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def bash(command: str) -> str:
    """A well-formed model reply that runs `command`."""
    return f"THOUGHT: test step\n\n```bash\n{command}\n```"


SUBMIT = bash(f"echo {MARKER} && echo done")


class ScriptedModel:
    """Returns canned replies in order and records the messages it was sent."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[list[dict[str, str]]] = []

    def query(self, messages: list[dict[str, str]]) -> str:
        self.calls.append([dict(m) for m in messages])
        if len(self.calls) > len(self.replies):
            raise AssertionError(f"ScriptedModel queried {len(self.calls)} times; only {len(self.replies)} replies")
        return self.replies[len(self.calls) - 1]


def sandbox_available() -> bool:
    """Can a sandbox start here? False without bwrap on Linux, or inside another sandbox."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            create_sandbox(folder).close()
        except SandboxUnavailable:
            return False
    return True
