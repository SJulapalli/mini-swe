# command-execution Specification

## Purpose
Run each agent command in a fresh, non-interactive bash subprocess, with a timeout, merged output, and truncation of large output.

## Requirements

### Requirement: Stateless subprocess execution
Each command SHALL run in a new `bash` subprocess, started in the configured working directory, that exits when the command finishes. No shell state SHALL persist between commands.

#### Scenario: Directory change does not persist
- **WHEN** one command runs `cd /tmp` and the next runs `pwd`
- **THEN** the second command prints the configured working directory, not `/tmp`

#### Scenario: Environment variable does not persist
- **WHEN** one command runs `export FOO=1` and the next runs `echo ${FOO:-unset}`
- **THEN** the second command prints `unset`

#### Scenario: Bash features are available
- **WHEN** a command uses bash-specific syntax such as `[[ -f setup.py ]] && echo yes`
- **THEN** it runs under `bash` rather than `/bin/sh`

### Requirement: Combined output and return code
The environment SHALL return the command's stdout and stderr merged into one string, in the order they were written, along with the process's return code.

#### Scenario: Stderr is captured
- **WHEN** a command writes `error` to stderr and exits with code 2
- **THEN** the result has output containing `error` and return code `2`

### Requirement: Execution timeout
Each command SHALL be limited by a configurable timeout (default 60 seconds). If the command exceeds it, the environment SHALL kill the process and report a timeout, including any partial output captured.

#### Scenario: Hanging command
- **WHEN** a command runs `sleep 1000` with a 1-second timeout
- **THEN** execution returns within a few seconds and reports a timeout instead of blocking the agent

#### Scenario: Background children killed
- **WHEN** a command that started child processes times out
- **THEN** the whole process group is terminated

### Requirement: Non-interactive environment
Commands SHALL run with stdin closed and with environment variables that turn off interactive pagers and progress bars (at least `PAGER=cat`, `MANPAGER=cat`, `LESS=-R`, `PIP_PROGRESS_BAR=off`, `TQDM_DISABLE=1`). These are added to the inherited environment.

#### Scenario: Command waiting for input
- **WHEN** a command tries to read from stdin, such as `read x; echo got:$x`
- **THEN** it receives end-of-file immediately instead of blocking

#### Scenario: Pager disabled
- **WHEN** a command such as `git log` would normally open a pager
- **THEN** its output is written directly and the command exits

### Requirement: Output truncation
Output longer than a configurable limit (default 10,000 characters) SHALL be truncated before it is added to the history. The truncated text SHALL keep the beginning and end of the output, with a notice in between saying how many characters were removed and suggesting a narrower command (for example `head`, `tail`, `grep`, or `sed -n`).

#### Scenario: Large output
- **WHEN** a command prints 50,000 characters and the limit is 10,000
- **THEN** the observation contains the first and last parts of the output, totaling at most about 10,000 characters, plus a truncation notice

#### Scenario: Small output
- **WHEN** a command's output is shorter than the limit
- **THEN** the observation contains the output unchanged

#### Scenario: Completion marker survives truncation
- **WHEN** a command's output begins with the completion marker and is longer than the limit
- **THEN** completion is detected from the untruncated output
