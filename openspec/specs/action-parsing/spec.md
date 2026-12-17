# action-parsing Specification

## Purpose
Validate each model reply and extract exactly one bash command from it, giving the model corrective feedback when a reply has zero blocks, several blocks, or a block that isn't bash.

## Requirements

### Requirement: Exactly one bash block
The parser SHALL find every fenced code block in a model reply. The reply SHALL be accepted only if it contains exactly one fenced code block and that block is tagged `bash`. The command SHALL be the block's contents with leading and trailing whitespace removed.

#### Scenario: Valid reply
- **WHEN** the reply is `THOUGHT: list files\n\n```bash\nls -la\n```\n`
- **THEN** the parser returns the command `ls -la`

#### Scenario: Multi-line command in one block
- **WHEN** the reply contains a single bash block with a heredoc spanning several lines
- **THEN** the parser returns the whole block contents as one command

#### Scenario: Chained command in one block
- **WHEN** the reply contains a single bash block with `cd repo && pytest -x`
- **THEN** the parser accepts it as one action and returns `cd repo && pytest -x`

### Requirement: Reject zero actions
The parser SHALL reject a reply that contains no fenced code blocks.

#### Scenario: Prose only
- **WHEN** the reply contains text but no fenced code block
- **THEN** the parser raises a format error saying exactly one bash block is required and none was found

### Requirement: Reject multiple actions
The parser SHALL reject a reply that contains more than one fenced code block, whatever their languages.

#### Scenario: Two bash blocks
- **WHEN** the reply contains two fenced `bash` blocks
- **THEN** the parser raises a format error saying exactly one bash block is required and 2 were found

### Requirement: Reject non-bash actions
The parser SHALL reject a reply whose only fenced code block has no language tag or a tag other than `bash`.

#### Scenario: Python block
- **WHEN** the reply's only code block is tagged `python`
- **THEN** the parser raises a format error saying the action must be a `bash` block

#### Scenario: Untagged block
- **WHEN** the reply's only code block has no language tag
- **THEN** the parser raises a format error saying the action must be a `bash` block

#### Scenario: Empty bash block
- **WHEN** the reply's only code block is tagged `bash` but contains only whitespace
- **THEN** the parser raises a format error saying the command is empty

### Requirement: Corrective feedback
Every format error SHALL produce a message that is appended to the history as a `user` message. The message SHALL say what was wrong and restate the required format: one short explanation of the reasoning, followed by exactly one bash block.

#### Scenario: Model receives correction
- **WHEN** a format error occurs
- **THEN** the next model query includes a `user` message describing the error and the required format
