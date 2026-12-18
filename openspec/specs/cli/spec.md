# cli Specification

## Purpose
Provide the `mini-swe` command for running the agent on a task from the terminal, showing progress, and saving the run history.

## Requirements

### Requirement: Run a task from the command line
The package SHALL provide a `mini-swe` console command. It takes a task as a positional argument and runs the agent with the current directory as the working directory.

#### Scenario: Basic invocation
- **WHEN** the user runs `mini-swe "Add a --verbose flag to main.py"`
- **THEN** the agent runs that task in the current directory and prints the exit status and result when it finishes

#### Scenario: Missing task
- **WHEN** the user runs `mini-swe` with no task
- **THEN** the command prints usage information and exits with a non-zero status

### Requirement: Configurable run options
The command SHALL accept options for the model name (`--model`), step limit (`--step-limit`), command timeout (`--timeout`), and working directory (`--cwd`). Each SHALL fall back to the default configuration when omitted. The command SHALL also accept `--no-sandbox`, which runs agent commands directly on the host; `--no-network`, which blocks network access inside the sandbox; and `--read-credentials`, which lets sandboxed commands read the user's stored credentials. Giving both `--no-sandbox` and `--no-network` SHALL be an error, because `--no-network` is enforced by the sandbox.

#### Scenario: Override step limit
- **WHEN** the user runs `mini-swe --step-limit 10 "<task>"`
- **THEN** the run stops with `LimitsExceeded` after at most 10 steps

#### Scenario: Model from environment
- **WHEN** `--model` is omitted and `MINI_SWE_MODEL` is set
- **THEN** the model named in `MINI_SWE_MODEL` is used

#### Scenario: Sandbox turned off
- **WHEN** the user runs `mini-swe --no-sandbox "<task>"`
- **THEN** agent commands run directly on the host with the user's normal permissions

#### Scenario: Credentials allowed
- **WHEN** the user runs `mini-swe --read-credentials "<task>"`
- **THEN** agent commands still run in the sandbox, and can read the user's stored credentials

#### Scenario: Credentials flag without the sandbox
- **WHEN** the user passes both `--no-sandbox` and `--read-credentials`
- **THEN** the run proceeds as with `--no-sandbox` alone, since nothing is blocked

#### Scenario: Conflicting flags
- **WHEN** the user passes both `--no-sandbox` and `--no-network`
- **THEN** the command exits non-zero with an error explaining the conflict

### Requirement: Show progress
While running, the command SHALL print each assistant reply and each observation to the terminal as it is appended.

#### Scenario: Live output
- **WHEN** a step finishes
- **THEN** the assistant reply and the observation for that step have been printed

### Requirement: Save history
The command SHALL accept an `--output <path>` option. When it is given, the command SHALL write a JSON file containing the exit status, the result, and the full message history when the run ends, including when it ends with `LimitsExceeded` or the user interrupts it.

#### Scenario: History saved on completion
- **WHEN** the user runs `mini-swe --output run.json "<task>"` and the run finishes
- **THEN** `run.json` contains the keys `exit_status`, `result`, and `messages`

#### Scenario: History saved on interrupt
- **WHEN** the user presses Ctrl-C during a run started with `--output run.json`
- **THEN** `run.json` is written with the history so far and exit status `Interrupted`
