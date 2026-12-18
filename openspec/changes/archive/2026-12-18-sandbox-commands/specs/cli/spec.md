## MODIFIED Requirements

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
