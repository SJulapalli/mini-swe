## ADDED Requirements

### Requirement: Prompt states the sandbox rules
When the sandbox is on, the system prompt SHALL tell the model that it can write only in the working folder and `$TMPDIR`, that it should install packages inside the working folder, whether stored credentials are available (and, if not, that private repositories and registries can't be reached), and whether the network is available. It SHALL tell the model not to spend steps trying to get around a sandbox denial. When the sandbox is off, the prompt SHALL NOT claim that these limits exist.

#### Scenario: Sandbox on
- **WHEN** the system prompt is rendered for a sandboxed run
- **THEN** it names the writable locations, the network status and the credential status

#### Scenario: Sandbox off
- **WHEN** the system prompt is rendered for a run with `--no-sandbox`
- **THEN** it contains no sandbox section
