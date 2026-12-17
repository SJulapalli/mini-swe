## Why

The model name and the provider API key currently come only from the shell environment. They have to be exported in every terminal, and a stale value is easy to pick up without noticing: the first smoke test failed because the shell held an invalid `ANTHROPIC_API_KEY`. A single `.env` file that takes precedence over the shell gives mini-swe one reliable place for its configuration. It also lets us keep those secrets out of the shell that the agent's own commands run in.

## What Changes

- Load mini-swe's configuration from a per-user dotenv file, by default `~/.config/mini-swe/.env` (or `$XDG_CONFIG_HOME/mini-swe/.env`). The `--env-file PATH` option or the `MINI_SWE_ENV_FILE` variable can name a different file. mini-swe never reads the `.env` of the repository the agent is working on.
- Values in the file **override** the same variables in the shell. Command-line flags still override both. Precedence: CLI flag > `.env` > shell > built-in default.
- Support these baseline settings from the environment or the file: `MINI_SWE_MODEL` (existing), `MINI_SWE_STEP_LIMIT`, `MINI_SWE_TIMEOUT`, and any provider key LiteLLM reads, such as `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`.
- Keep `.env` values away from the agent's commands. Variables loaded from the file are removed from every command subprocess's environment, and their secret values are replaced with `[REDACTED]` in command output before it reaches the history or the saved file.
- Report which env file was loaded (path only, never values). Fail clearly if an explicitly requested file is missing or a numeric setting is malformed.
- Add `.env` to `.gitignore` and commit a `.env.example` template.

## Capabilities

### New Capabilities
- `env-file`: Locating and loading the dotenv file, precedence between the file, shell, and CLI flags, the baseline `MINI_SWE_*` settings, and isolating and redacting loaded values from agent command execution.

### Modified Capabilities
<!-- None. The cli and command-execution specs exist only in the unarchived
     minimal-bash-agent change, so this change's behavior lives in the new env-file
     capability rather than as deltas against them. -->

## Impact

- **Code:** a new `src/mini_swe/config.py` (find and load the env file, resolve settings). `cli.py` gains `--env-file` and resolves defaults after loading. `LocalEnvironment` takes the loaded values so it can strip and redact them.
- **Dependencies:** `python-dotenv`, declared directly. It is already installed transitively through `litellm`.
- **Repo files:** `.gitignore` (add `.env`), a new `.env.example`, and README configuration docs.
- **Behavior change:** if a `.env` sets a provider key, it now replaces the shell's value for mini-swe, and agent commands no longer see that variable.
