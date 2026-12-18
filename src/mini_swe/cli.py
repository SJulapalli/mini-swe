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
from mini_swe.sandbox import Sandbox, SandboxUnavailable, create_sandbox


def build_parser() -> argparse.ArgumentParser:
    # Setting flags default to None so the env file and shell can fill them in later.
    defaults = AgentConfig()
    parser = argparse.ArgumentParser(
        prog="mini-swe",
        description="Run a minimal coding agent whose only tool is bash. "
        "Commands run in a sandbox that can write only to the working folder.",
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
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="run commands directly on this machine, with all your permissions",
    )
    parser.add_argument(
        "--no-network", action="store_true", help="block network access inside the sandbox"
    )
    parser.add_argument(
        "--read-credentials",
        action="store_true",
        help="let sandboxed commands read your stored logins (e.g. ~/.ssh, the macOS Keychain)",
    )
    parser.add_argument("--output", help="write {exit_status, result, messages} as JSON to this path")
    return parser


def print_message(message: dict[str, str]) -> None:
    if message["role"] == "system":
        return
    label = {"assistant": "AGENT", "user": "OBSERVATION"}[message["role"]]
    print(f"\n──── {label} ────\n{message['content']}", flush=True)


def sandbox_status(sandbox: Sandbox | None) -> str:
    if sandbox is None:
        return "Sandbox: OFF. Commands run directly on this machine with all your permissions."
    network = "allowed" if sandbox.network else "blocked"
    credentials = "READABLE" if sandbox.credentials else "blocked"
    return f"Sandbox: on. Writable: {sandbox.cwd}. Network: {network}. Credentials: {credentials}."


def save_run(path: str, data: dict[str, object]) -> None:
    """Write the run to `path`, which was fully resolved before the agent started.

    This runs outside the sandbox, so it must not follow a link that the agent put there.
    """
    try:
        if os.path.realpath(path) != path:
            raise OSError("the path was replaced with a link during the run")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    except OSError as e:
        print(f"Could not save the run to {path}: {e}", file=sys.stderr)
        return
    with open(fd, "w") as f:
        json.dump(data, f, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.no_sandbox and args.no_network:
        parser.error("--no-network is enforced by the sandbox, so it can't be used with --no-sandbox")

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

    sandbox = None
    if not args.no_sandbox:
        try:
            sandbox = create_sandbox(
                args.cwd,
                network=not args.no_network,
                credentials=args.read_credentials,
                env_file=str(path) if path else None,
            )
        except SandboxUnavailable as e:
            parser.error(f"{e}\nTo run commands directly on this machine instead, pass --no-sandbox.")
    try:
        print(sandbox_status(sandbox), file=sys.stderr)
        config = AgentConfig(step_limit=settings.step_limit, timeout=settings.timeout)
        env = LocalEnvironment(
            cwd=args.cwd, timeout=settings.timeout, hidden_env=env_values, sandbox=sandbox
        )
        agent = Agent(LitellmModel(settings.model), env, config, on_message=print_message)
        return run_agent(agent, args.task, args.output)
    finally:
        if sandbox:
            sandbox.close()


def run_agent(agent: Agent, task: str, output: str | None) -> int:
    """Run the task, save the history if asked, and return the process exit code."""
    output_path = os.path.realpath(output) if output else None

    exit_status, result = "Interrupted", ""
    try:
        exit_status, result, _ = agent.run(task)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
    except Exception as e:
        exit_status, result = type(e).__name__, str(e)
        raise
    finally:
        if output_path:
            save_run(
                output_path,
                {"exit_status": exit_status, "result": result, "messages": agent.messages},
            )
    print(f"\n════ Exit status: {exit_status} ════\n{result}")
    if exit_status == "Submitted":
        return 0
    return 130 if exit_status == "Interrupted" else 1


if __name__ == "__main__":
    sys.exit(main())
