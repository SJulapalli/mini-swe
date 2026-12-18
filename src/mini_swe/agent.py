"""The agent loop: query the model, run exactly one bash command, append the output, repeat."""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from typing import Callable, NamedTuple

from mini_swe import prompts
from mini_swe.environment import Environment, ExecutionTimeoutError, truncate_output
from mini_swe.model import Model

__all__ = [
    "Agent",
    "AgentConfig",
    "ExecutionTimeoutError",
    "FormatError",
    "LimitsExceeded",
    "RunResult",
    "Submitted",
    "parse_action",
]


class FormatError(Exception):
    """The reply did not contain exactly one bash block (non-terminating)."""


class Submitted(Exception):
    """The agent printed the completion marker (terminating). args[0] is the result."""


class LimitsExceeded(Exception):
    """The step limit was reached (terminating)."""


# Any fenced block: captures the language tag (possibly empty) and the body.
_BLOCK_RE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)


def parse_action(reply: str) -> str:
    """Return the single bash command in `reply`, or raise FormatError."""
    blocks = _BLOCK_RE.findall(reply)
    if not blocks:
        raise FormatError("Exactly one bash block is required and none was found.")
    if len(blocks) > 1:
        raise FormatError(f"Exactly one bash block is required and {len(blocks)} were found.")
    lang, body = blocks[0]
    lang = lang.strip()
    if lang != "bash":
        got = f"`{lang}`" if lang else "no language tag"
        raise FormatError(f"The action must be a `bash` block, but the block has {got}.")
    command = body.strip()
    if not command:
        raise FormatError("The bash block is empty; the command is empty.")
    return command


@dataclass
class AgentConfig:
    system_template: str = prompts.SYSTEM_TEMPLATE
    instance_template: str = prompts.INSTANCE_TEMPLATE
    format_error_template: str = prompts.FORMAT_ERROR_TEMPLATE
    timeout_template: str = prompts.TIMEOUT_TEMPLATE
    observation_template: str = prompts.OBSERVATION_TEMPLATE
    step_limit: int = 50  # model queries per run; 0 means unlimited
    timeout: float = 60  # seconds per command; pass the same value to the environment
    output_limit: int = 10_000  # characters of output kept per observation


class RunResult(NamedTuple):
    exit_status: str  # "Submitted" or "LimitsExceeded"
    result: str
    messages: list[dict[str, str]]


class Agent:
    def __init__(
        self,
        model: Model,
        env: Environment,
        config: AgentConfig | None = None,
        on_message: Callable[[dict[str, str]], None] | None = None,
    ):
        self.model = model
        self.env = env
        self.config = config or AgentConfig()
        self.on_message = on_message
        self.messages: list[dict[str, str]] = []
        self.n_steps = 0

    def render(self, template: str, **fields: object) -> str:
        sandbox = self.env.sandbox
        background_survives = sandbox is None or sandbox.background_survives
        defaults = {
            "cwd": self.env.cwd,
            "os": f"{platform.system()} {platform.release()}",
            "timeout": f"{self.config.timeout:g}",
            "step_limit": self.config.step_limit,
            "sandbox": prompts.sandbox_rules(sandbox.network, sandbox.credentials) if sandbox else "",
            "background": (
                prompts.BACKGROUND_SURVIVES if background_survives else prompts.BACKGROUND_ENDS
            ),
        }
        return template.format(**(defaults | fields))

    def add_message(self, role: str, content: str) -> None:
        message = {"role": role, "content": content}
        self.messages.append(message)
        if self.on_message:
            self.on_message(message)

    def run(self, task: str) -> RunResult:
        cfg = self.config
        self.messages, self.n_steps = [], 0
        self.add_message("system", self.render(cfg.system_template))
        self.add_message("user", self.render(cfg.instance_template, task=task))
        while True:
            try:
                self.step()
            except FormatError as e:
                self.add_message("user", self.render(cfg.format_error_template, error=e))
            except ExecutionTimeoutError as e:
                output = truncate_output(e.output, cfg.output_limit)
                self.add_message("user", self.render(cfg.timeout_template, output=output))
            except Submitted as e:
                return RunResult("Submitted", e.args[0], self.messages)
            except LimitsExceeded as e:
                return RunResult("LimitsExceeded", str(e), self.messages)

    def step(self) -> None:
        """One model query and at most one command. Raises to end the step early."""
        cfg = self.config
        if 0 < cfg.step_limit <= self.n_steps:
            raise LimitsExceeded(f"Step limit of {cfg.step_limit} reached without submitting.")
        self.n_steps += 1
        reply = self.model.query(self.messages)
        self.add_message("assistant", reply)
        result = self.env.execute(parse_action(reply))
        # Check the untruncated output, so a long diff cannot hide the marker.
        first_line, _, rest = result["output"].lstrip().partition("\n")
        if first_line.strip() == prompts.MARKER:
            raise Submitted(rest)
        output = truncate_output(result["output"], cfg.output_limit)
        self.add_message(
            "user",
            self.render(cfg.observation_template, returncode=result["returncode"], output=output),
        )
