# env-file Specification

## Purpose
Load mini-swe's configuration (model, provider API keys, and run settings) from a per-user dotenv file that takes precedence over the shell, while keeping its values hidden from, and redacted out of, the agent's commands.

## Requirements

### Requirement: Env file location
mini-swe SHALL find its env file in this order: the `--env-file PATH` option; otherwise the `MINI_SWE_ENV_FILE` variable from the shell; otherwise `$XDG_CONFIG_HOME/mini-swe/.env` when `XDG_CONFIG_HOME` is set; otherwise `~/.config/mini-swe/.env`. mini-swe SHALL NOT load a `.env` file from the current directory or from the agent's working directory.

#### Scenario: Default per-user file
- **WHEN** neither `--env-file` nor `MINI_SWE_ENV_FILE` is given, `XDG_CONFIG_HOME` is unset, and `~/.config/mini-swe/.env` exists
- **THEN** that file is loaded

#### Scenario: XDG config home
- **WHEN** `XDG_CONFIG_HOME=/tmp/cfg` and `/tmp/cfg/mini-swe/.env` exists
- **THEN** `/tmp/cfg/mini-swe/.env` is loaded

#### Scenario: Explicit file
- **WHEN** the user runs `mini-swe --env-file ./my.env "<task>"`
- **THEN** `./my.env` is loaded instead of the default file

#### Scenario: Target repo's .env is ignored
- **WHEN** mini-swe runs in a directory containing its own `.env` and no per-user file exists
- **THEN** no env file is loaded and the repo's `.env` values are not used

### Requirement: Missing env file handling
A missing default env file SHALL be skipped silently. If a file named explicitly by `--env-file` or `MINI_SWE_ENV_FILE` does not exist, mini-swe SHALL exit with a non-zero status and an error naming the path, before contacting the model.

#### Scenario: No default file
- **WHEN** the default env file does not exist
- **THEN** mini-swe runs using shell variables and defaults, with no error

#### Scenario: Explicit file missing
- **WHEN** the user passes `--env-file /nope/.env` and that path does not exist
- **THEN** mini-swe exits non-zero with an error mentioning `/nope/.env`

### Requirement: File values override the shell
A variable defined in the env file SHALL take precedence over the same variable in the shell environment, inside the mini-swe process. This includes provider API keys read by the model adapter.

#### Scenario: Stale shell key is replaced
- **WHEN** the shell has `ANTHROPIC_API_KEY=old` and the env file sets `ANTHROPIC_API_KEY=new`
- **THEN** the model adapter uses `new`

#### Scenario: Shell-only variable still works
- **WHEN** a variable is set in the shell and not in the env file
- **THEN** mini-swe uses the shell value

### Requirement: Baseline settings from the environment
mini-swe SHALL read `MINI_SWE_MODEL`, `MINI_SWE_STEP_LIMIT` (integer), and `MINI_SWE_TIMEOUT` (number of seconds) from the merged environment after loading the env file. Each setting SHALL resolve in the order: CLI flag, then env file, then shell, then built-in default. A malformed numeric value SHALL cause a non-zero exit with an error naming the variable.

#### Scenario: Settings from file
- **WHEN** the env file sets `MINI_SWE_MODEL=m1`, `MINI_SWE_STEP_LIMIT=7`, and `MINI_SWE_TIMEOUT=15`, and no flags are given
- **THEN** the run uses model `m1`, a step limit of 7, and a 15-second timeout

#### Scenario: Flag beats file
- **WHEN** the env file sets `MINI_SWE_STEP_LIMIT=7` and the user passes `--step-limit 3`
- **THEN** the step limit is 3

#### Scenario: Malformed number
- **WHEN** the env file sets `MINI_SWE_STEP_LIMIT=lots`
- **THEN** mini-swe exits non-zero with an error mentioning `MINI_SWE_STEP_LIMIT`

### Requirement: Loaded variables hidden from agent commands
Every variable loaded from the env file SHALL be removed from the environment of the subprocesses that run the agent's commands. It is removed even if the shell also defined it.

#### Scenario: Key not visible to commands
- **WHEN** the env file sets `ANTHROPIC_API_KEY` and the agent runs `echo ${ANTHROPIC_API_KEY:-unset}`
- **THEN** the command prints `unset`

#### Scenario: Other variables still inherited
- **WHEN** the agent runs `echo $HOME`
- **THEN** the command prints the shell's home directory

### Requirement: Secret values redacted from output
Command output SHALL have every env-file value of 8 or more characters replaced with `[REDACTED]` before it is used for completion detection, added to the history, or saved. This applies to the values of all loaded variables except those whose names start with `MINI_SWE_`. Partial output from a timed-out command SHALL be redacted the same way. Redaction SHALL apply whether or not the sandbox is on.

#### Scenario: Agent reads the env file without the sandbox
- **WHEN** the run uses `--no-sandbox`, the env file sets `ANTHROPIC_API_KEY=sk-ant-secret123`, and the agent runs `cat ~/.config/mini-swe/.env`
- **THEN** the observation shows `ANTHROPIC_API_KEY=[REDACTED]` and the history never contains `sk-ant-secret123`

#### Scenario: Agent reads the env file in the sandbox
- **WHEN** the sandbox is on and the agent runs `cat ~/.config/mini-swe/.env`
- **THEN** the observation contains none of the file's contents

#### Scenario: Settings not redacted
- **WHEN** the env file sets `MINI_SWE_MODEL=anthropic/claude-sonnet-5-5` and a command prints that string
- **THEN** the output is unchanged

### Requirement: Report the loaded file
When an env file is loaded, mini-swe SHALL print its path and the names (never the values) of the variables it set.

#### Scenario: Load message
- **WHEN** the env file sets `ANTHROPIC_API_KEY` and `MINI_SWE_MODEL`
- **THEN** mini-swe prints the file path and the names `ANTHROPIC_API_KEY, MINI_SWE_MODEL`, without their values

### Requirement: Repository hygiene
The repository SHALL ignore `.env` files in git and SHALL include a committed `.env.example` that lists the supported variables with placeholder values.

#### Scenario: Example file
- **WHEN** a user copies `.env.example` to `~/.config/mini-swe/.env` and fills in a key and model
- **THEN** `mini-swe "<task>"` runs with no other configuration
