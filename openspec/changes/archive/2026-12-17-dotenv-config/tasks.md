## 1. Setup

- [x] 1.1 Add `python-dotenv>=1.0` to `dependencies` in `pyproject.toml` and reinstall
- [x] 1.2 Add `.env` (and `*.env` except `.env.example`) to `.gitignore`
- [x] 1.3 Add `tests/conftest.py` with an autouse fixture that sets `XDG_CONFIG_HOME` to a temp directory, removes `MINI_SWE_ENV_FILE`, and snapshots and restores `os.environ`, then confirm the existing suite still passes

## 2. Config Module

- [x] 2.1 Implement `find_env_file(cli_path, environ) -> (Path | None, explicit: bool)` in `src/mini_swe/config.py`: `--env-file`, then `MINI_SWE_ENV_FILE`, then `$XDG_CONFIG_HOME/mini-swe/.env`, then `~/.config/mini-swe/.env`
- [x] 2.2 Implement `load_env_file(path) -> dict[str, str]` using `dotenv_values`, dropping keys with no value
- [x] 2.3 Implement `resolve_settings(model, step_limit, timeout, environ) -> Settings`: flag, then environ, then default, with `ValueError` naming the variable for a malformed `MINI_SWE_STEP_LIMIT` or `MINI_SWE_TIMEOUT`
- [x] 2.4 Write `tests/test_config.py`: each location rule (flag, `MINI_SWE_ENV_FILE`, XDG, home fallback), cwd `.env` ignored, quoting and `export` parsing, flag beats environ beats default, malformed numbers

## 3. Command Isolation

- [x] 3.1 Add a `hidden_env: Mapping[str, str]` parameter to `LocalEnvironment` and remove those keys from the subprocess environment
- [x] 3.2 Redact values of 8 or more characters (keys not starting with `MINI_SWE_`, longest first) as `[REDACTED]` in command output and in timeout partial output
- [x] 3.3 Add environment tests: a hidden key prints `unset` even when set in the shell, `HOME` is still inherited, a secret in output is redacted, `MINI_SWE_*` and short values are not redacted, timeout output is redacted

## 4. CLI Integration

- [x] 4.1 Add the `--env-file` option. Change the `--model`, `--step-limit`, and `--timeout` defaults to `None`, with help text naming the variable and default
- [x] 4.2 In `main`: find the file, exit with `parser.error` if an explicit file is missing, load it, `os.environ.update(values)`, print the path and variable names to stderr, resolve settings (`parser.error` on `ValueError`), and pass `hidden_env=values` to `LocalEnvironment`
- [x] 4.3 Add CLI tests: settings come from the file, a flag overrides the file, the file overrides a stale shell key (the model adapter sees the new value through `os.environ`), a missing explicit file errors before the model is built, a malformed number errors, the load message has names but no values, and a run where the agent `cat`s the env file saves no secret in `--output`

## 5. Docs and Verification

- [x] 5.1 Add a committed `.env.example` listing `MINI_SWE_MODEL`, `MINI_SWE_STEP_LIMIT`, `MINI_SWE_TIMEOUT`, `ANTHROPIC_API_KEY`, and `OPENAI_API_KEY` with placeholders
- [x] 5.2 Update the README's Usage and Configuration sections: file location, precedence, that commands never see file variables, the redaction caveat, and where to put credentials that commands need
- [x] 5.3 Run the full test suite and fix failures
- [x] 5.4 Manual check: put a valid key in `~/.config/mini-swe/.env`, re-run the smoke test from `minimal-bash-agent` with a stale `ANTHROPIC_API_KEY` still exported in the shell, and confirm it authenticates using the file's key
