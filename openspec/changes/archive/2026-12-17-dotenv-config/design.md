## Context

mini-swe currently reads `MINI_SWE_MODEL` from the shell, and LiteLLM reads provider keys such as `ANTHROPIC_API_KEY` from the shell. Every command the agent runs inherits the full shell environment (`os.environ | NONINTERACTIVE_ENV`), so any key in the shell can be printed with `env` and end up in the history and the saved run file. The user wants one `.env` file as the source of baseline configuration, taking precedence over the shell. It should be a per-user file at `~/.config/mini-swe/.env`, because mini-swe usually runs inside a target repository that may have its own unrelated `.env`.

## Goals / Non-Goals

**Goals:**
- One per-user file for the model name, provider keys, and baseline run settings.
- Precedence: CLI flag > env file > shell > default.
- Values from the file never reach the agent's commands, and secrets from the file are redacted if they show up in output anyway.
- Tests never read the developer's real config file.

**Non-Goals:**
- Redacting or hiding secrets that come only from the shell. Shell behavior is unchanged.
- A config format other than dotenv (TOML or YAML), or several layered env files.
- Real sandboxing. Redaction is a defense-in-depth measure, not a security boundary.
- Reading the target repository's `.env`.

## Decisions

### 1. A new `config.py` module that takes its environment as a parameter
`config.py` holds three pure functions:
- `find_env_file(cli_path, environ) -> (path | None, explicit)`
- `load_env_file(path) -> dict[str, str]`
- `resolve_settings(args, environ) -> Settings`

They take `environ` as a parameter instead of reading `os.environ` directly, so tests can pass plain dicts. `cli.main` is the only place that touches the real process environment. *Alternative:* load inside `LitellmModel`. Rejected: the step limit and timeout also come from the file, and loading belongs at process start-up, not in the model adapter.

### 2. Parse with `python-dotenv`'s `dotenv_values`
`dotenv_values` handles quoting, `export` prefixes, comments, and `${VAR}` interpolation. Keys with no value (`None`) are dropped. We declare `python-dotenv>=1.0` directly instead of relying on LiteLLM's dependency on it. *Alternative:* a hand-written parser (about 15 lines). Rejected because quoting edge cases are easy to get wrong, and the package is already installed.

### 3. Apply file values to `os.environ`, overriding the shell
After loading, `cli.main` calls `os.environ.update(values)`. LiteLLM then picks up the right key for whichever provider the model name points to, with no mapping from provider to variable in our code. *Alternative:* keep values out of `os.environ` and pass `api_key=` to `litellm.completion`. Rejected: it needs a table of which variable each provider uses, and it breaks providers that need several variables (Azure, Bedrock, Vertex).

### 4. Resolve settings after loading, so flags have `None` defaults
argparse defaults for `--model`, `--step-limit`, and `--timeout` become `None`. After the env file is applied, each setting resolves as `flag if not None else environ.get(VAR) or default`. The help text names the variable and the default. Numbers are parsed with explicit error messages naming the variable. *Alternative:* a two-pass parse that pre-reads `--env-file` and then builds the defaults. Rejected: more code for the same result.

### 5. Location: flag, then `MINI_SWE_ENV_FILE`, then the XDG config path
The default is `$XDG_CONFIG_HOME/mini-swe/.env`, falling back to `~/.config/mini-swe/.env`. We use the XDG path directly, without `platformdirs`, on macOS too, because `~/.config` is the convention for CLI tools there and it avoids another dependency. `MINI_SWE_ENV_FILE` is read from the shell only, since it can't meaningfully be set inside the file it points to. A missing default file is fine. A missing *explicit* file is an error, because the user clearly expected it to load.

### 6. `LocalEnvironment` strips and redacts the loaded values
`LocalEnvironment(cwd, timeout, hidden_env: Mapping[str, str] = {})`:
- **Strip:** removes every key in `hidden_env` from the subprocess env (after the merge with `NONINTERACTIVE_ENV`).
- **Redact:** replaces each value of 8 or more characters whose key doesn't start with `MINI_SWE_` with `[REDACTED]`, in both normal output and partial output from a timeout. Longer values are replaced first, so a value that contains another value is fully hidden.

Doing this in the environment, which is where output enters the agent, means `Agent`, the history, and the saved file only ever see redacted text, and the agent loop needs no changes. *Alternatives:* redacting in `Agent` (it would need to know about secrets, which isn't the loop's job) or only in the saved JSON (the model would still see the secret in its context and could repeat it in a reply).

The 8-character minimum and the `MINI_SWE_` exemption keep short or non-secret values (`7`, `true`, model names) from corrupting unrelated output.

### 7. Report names, never values
After loading, the CLI prints `Loaded env file <path>: NAME1, NAME2` to stderr. This makes the override rule visible, since a variable in the file silently wins over the shell, without printing secrets.

### 8. Test isolation
An autouse fixture in `tests/conftest.py`:
- points `XDG_CONFIG_HOME` at a temp directory and removes `MINI_SWE_ENV_FILE`, so no test reads the real `~/.config/mini-swe/.env`;
- snapshots `os.environ` and restores it afterwards, because `cli.main` mutates the process environment.

## Risks / Trade-offs

- **The file overriding the shell may surprise someone who `export`s a key expecting it to win.** → The load message lists the overridden names, and the README documents the precedence. `--env-file /dev/null` effectively disables the file.
- **A command that legitimately needs a credential from the file (for example `GITHUB_TOKEN` for `gh`) won't see it.** → This is by design. The README says to put credentials that commands need in the shell, not in mini-swe's env file.
- **Redaction is exact-substring only, so an encoded, split, or partial secret gets through.** → It's documented as defense-in-depth. The real fix is sandboxing (a later change).
- **The agent could still read the file and send it elsewhere, for example with `curl`.** → Redaction doesn't prevent exfiltration, only exposure in the history. This is the same unsandboxed risk the README already warns about.
- **Interpolation in `dotenv_values` reads `os.environ`, so `${HOME}` in the file expands from the shell.** → This is the expected dotenv behavior.

## Open Questions

- Should shell-only provider keys (`*_API_KEY`) also be removed from command subprocesses? Doing so would close the existing leak for users who don't use an env file, but it could break tasks that need those keys. It's deferred.
