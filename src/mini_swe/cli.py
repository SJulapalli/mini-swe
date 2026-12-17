"""Command-line entry point: `mini-swe "<task>"`."""

from __future__ import annotations

import argparse
import json
import os
import sys

from mini_swe.agent import Agent, AgentConfig
from mini_swe.config import find_env_file, load_env_file, resolve_settings
from mini_swe.environment import LocalEnvironment
from mini_swe.model import LitellmModel


def build_parser() -> argparse.ArgumentParser:
    # Setting flags default to None so the env file and shell can fill them in later.
    defaults = AgentConfig()
    parser = argparse.ArgumentParser(
        prog="mini-swe",
        description="Run a minimal coding agent whose only tool is bash. "
        "WARNING: commands run unsandboxed on this machine.",
        epilog="Settings resolve as: flag > env file > shell > default.",
    )
    parser.add_argument("task", help="the task to solve, in plain language")
    parser.add_argument("--model", help="LiteLLM model name (default: $MINI_SWE_MODEL)")
    parser.add_argument(
        "--step-limit",
        type=int,
        help=f"max model queries; 0 = unlimited (default: $MINI_SWE_STEP_LIMIT or {defaults.step_limit})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        help=f"seconds per command (default: $MINI_SWE_TIMEOUT or {defaults.timeout:g})",
    )
    parser.add_argument(
        "--env-file",
        help="dotenv file whose values override the shell and are hidden from agent commands "
        "(default: $MINI_SWE_ENV_FILE or ~/.config/mini-swe/.env)",
    )
    parser.add_argument("--cwd", default=os.getcwd(), help="working directory (default: current directory)")
    parser.add_argument("--output", help="write {exit_status, result, messages} as JSON to this path")
    return parser


def print_message(message: dict[str, str]) -> None:
    if message["role"] == "system":
        return
    label = {"assistant": "AGENT", "user": "OBSERVATION"}[message["role"]]
    print(f"\n──── {label} ────\n{message['content']}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    path, explicit = find_env_file(args.env_file, os.environ)
    env_values: dict[str, str] = {}
    if path is not None:
        if explicit and not path.exists():
            parser.error(f"env file not found: {path}")
        env_values = load_env_file(path)
        os.environ.update(env_values)  # file beats shell; LiteLLM reads provider keys from here
        names = ", ".join(sorted(env_values)) or "no variables"
        print(f"Loaded env file {path}: {names}", file=sys.stderr)

    try:
        settings = resolve_settings(args.model, args.step_limit, args.timeout, os.environ)
    except ValueError as e:
        parser.error(str(e))
    if not settings.model:
        parser.error("no model given: pass --model or set MINI_SWE_MODEL in the env file or shell")

    config = AgentConfig(step_limit=settings.step_limit, timeout=settings.timeout)
    env = LocalEnvironment(cwd=args.cwd, timeout=settings.timeout, hidden_env=env_values)
    agent = Agent(LitellmModel(settings.model), env, config, on_message=print_message)

    exit_status, result = "Interrupted", ""
    try:
        exit_status, result, _ = agent.run(args.task)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
    except Exception as e:
        exit_status, result = type(e).__name__, str(e)
        raise
    finally:
        if args.output:
            with open(args.output, "w") as f:
                json.dump(
                    {"exit_status": exit_status, "result": result, "messages": agent.messages},
                    f,
                    indent=2,
                )
    print(f"\n════ Exit status: {exit_status} ════\n{result}")
    if exit_status == "Submitted":
        return 0
    return 130 if exit_status == "Interrupted" else 1


if __name__ == "__main__":
    sys.exit(main())
