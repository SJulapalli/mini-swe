# system-prompt Specification

## Purpose
Define the prompts that tell the model its purpose, that bash is its only tool, the response format, the stateless execution model, and the completion protocol.

## Requirements

### Requirement: System prompt states purpose and single tool
The system prompt SHALL tell the model that it is a software engineering agent solving a task in a code repository, and that its only way to act is to run bash commands. It SHALL state that there are no other tools, and that viewing, searching, and editing files must all be done with shell commands.

#### Scenario: Prompt content
- **WHEN** the system prompt is rendered
- **THEN** it describes the agent's purpose, names bash as its only tool, and says that no other tools exist

### Requirement: Prompt states the response format
The system prompt SHALL require every reply to contain a short explanation of the reasoning followed by exactly one fenced `bash` code block, and SHALL include an example of a correct reply.

#### Scenario: Format rules included
- **WHEN** the system prompt is rendered
- **THEN** it states the one-bash-block rule and contains an example reply that the action parser accepts

### Requirement: Prompt states the execution model
The system prompt SHALL tell the model that each command runs in a new subprocess, so directory changes and environment variables do not carry over. It SHALL say that interactive programs (such as `vim`, `less`, `nano`, or `python` with no script) are not supported, and that commands are subject to a timeout.

#### Scenario: Statelessness explained
- **WHEN** the system prompt is rendered
- **THEN** it tells the model to chain commands, for example `cd dir && cmd`, rather than relying on earlier `cd` or `export` commands

### Requirement: Prompt states the sandbox rules
When the sandbox is on, the system prompt SHALL tell the model that it can write only in the working folder and `$TMPDIR`, that it should install packages inside the working folder, whether stored credentials are available (and, if not, that private repositories and registries can't be reached), and whether the network is available. It SHALL tell the model not to spend steps trying to get around a sandbox denial. When the sandbox is off, the prompt SHALL NOT claim that these limits exist.

#### Scenario: Sandbox on
- **WHEN** the system prompt is rendered for a sandboxed run
- **THEN** it names the writable locations, the network status and the credential status

#### Scenario: Sandbox off
- **WHEN** the system prompt is rendered for a run with `--no-sandbox`
- **THEN** it contains no sandbox section

### Requirement: Prompt states the completion protocol
The system prompt SHALL tell the model to finish by running a command whose first line of output is `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`, and that it can run no further commands after that.

#### Scenario: Completion instructions included
- **WHEN** the system prompt is rendered
- **THEN** it includes the exact marker string and an example completion command

### Requirement: Task prompt
The task prompt (the first `user` message) SHALL contain the user's task text verbatim and SHALL include the working directory and basic system information (operating system name).

#### Scenario: Task rendered
- **WHEN** a run starts with the task `Fix the failing test in test_utils.py`
- **THEN** the first `user` message contains that exact text and the working directory path

### Requirement: Configurable templates
The system prompt, task prompt, format-error message, and timeout message SHALL be templates in the agent configuration. They SHALL be replaceable without changing the agent loop code.

#### Scenario: Custom system prompt
- **WHEN** the agent is built with a custom system template
- **THEN** the first message of the history is the rendered custom template
