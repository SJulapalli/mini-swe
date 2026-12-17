"""Locate and load mini-swe's per-user env file, and resolve run settings.

Precedence for every setting: CLI flag > env file > shell > built-in default. The env file
wins over the shell because cli.main() applies its values to os.environ before resolving.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, TypeVar

from dotenv import dotenv_values

from mini_swe.agent import AgentConfig

T = TypeVar("T")


@dataclass(frozen=True)
class Settings:
    model: str | None
    step_limit: int
    timeout: float


def default_env_file(environ: Mapping[str, str]) -> Path:
    """$XDG_CONFIG_HOME/mini-swe/.env, else ~/.config/mini-swe/.env."""
    if environ.get("XDG_CONFIG_HOME"):
        base = Path(environ["XDG_CONFIG_HOME"])
    elif environ.get("HOME"):
        base = Path(environ["HOME"]) / ".config"
    else:
        base = Path.home() / ".config"
    return base / "mini-swe" / ".env"


def find_env_file(cli_path: str | None, environ: Mapping[str, str]) -> tuple[Path | None, bool]:
    """Return (path, explicit). An explicit path is returned even if missing; the caller
    reports it. The default path is returned only if it exists. The current directory's
    .env is never considered: it belongs to the repo being worked on, not to mini-swe."""
    if cli_path:
        return Path(cli_path).expanduser(), True
    if environ.get("MINI_SWE_ENV_FILE"):
        return Path(environ["MINI_SWE_ENV_FILE"]).expanduser(), True
    path = default_env_file(environ)
    return (path if path.is_file() else None), False


def load_env_file(path: Path) -> dict[str, str]:
    """Parse a dotenv file. Keys with no `=` (value None) are dropped."""
    return {k: v for k, v in dotenv_values(path).items() if v is not None}


def resolve_settings(
    model: str | None,
    step_limit: int | None,
    timeout: float | None,
    environ: Mapping[str, str],
) -> Settings:
    """Flag if given, else the environment variable, else the default.

    Raises ValueError naming the variable if a numeric value is malformed.
    """
    defaults = AgentConfig()

    def pick(flag: T | None, var: str, parse: Callable[[str], T], kind: str, default: T) -> T:
        if flag is not None:
            return flag
        raw = environ.get(var, "").strip()
        if not raw:
            return default
        try:
            return parse(raw)
        except ValueError:
            raise ValueError(f"{var} must be {kind}, got {raw!r}") from None

    return Settings(
        model=model or environ.get("MINI_SWE_MODEL") or None,
        step_limit=pick(step_limit, "MINI_SWE_STEP_LIMIT", int, "an integer", defaults.step_limit),
        timeout=pick(timeout, "MINI_SWE_TIMEOUT", float, "a number of seconds", defaults.timeout),
    )
