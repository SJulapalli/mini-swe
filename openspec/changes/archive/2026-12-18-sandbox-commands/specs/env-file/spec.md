## MODIFIED Requirements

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
