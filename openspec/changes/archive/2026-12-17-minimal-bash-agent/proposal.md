## Why

Most coding agents ship a large set of tools: file viewers, editors, search, and language servers. That makes them hard to understand, debug, and run in different sandboxes. Bash is the one tool from which all the others can be built, and current models already use it well. This repo is empty, so we want to start with the smallest agent that can still solve real software-engineering tasks: a loop around a language model whose only action is running a bash command.

## What Changes

- Add a Python package with a step-based agent loop. Each step sends the conversation to a language model, takes the single bash command from the reply, runs it, and adds the output to the conversation as the next message.
- Validate every model reply: it must contain exactly one action, written as a fenced `bash` code block. If it has zero blocks, several blocks, or a block in another language, the reply is rejected and the model gets a corrective message. This uses a step but runs nothing.
- Run each command in a fresh `bash` subprocess. No shell state (working directory, environment variables, shell functions) carries over from one command to the next.
- Add a completion marker: the agent ends the task by running a command whose output starts with a fixed sentinel string. The loop detects it and stops, so the run never stalls waiting for a signal that it's finished.
- Guard against commands that hang: each command has a timeout, stdin is closed, and interactive pagers are turned off.
- Enforce a step limit per task. If the agent hasn't finished when the limit is reached, the run stops and reports that the limit was exceeded.
- Add a system prompt that states the agent's purpose and that bash is its only tool, plus the response format and the completion protocol.
- Add a small command-line entry point (`mini-swe "<task>"`) that runs the agent in the current directory and can save the conversation history to a file.

## Capabilities

### New Capabilities
- `agent-loop`: The step loop: querying the model, appending messages to a linear history, enforcing the step limit, and detecting completion through the marker.
- `action-parsing`: Validates a model reply and extracts exactly one bash command from it. Covers the error messages for replies with zero blocks, several blocks, or a block that isn't bash.
- `command-execution`: Runs one command in a stateless bash subprocess: working directory, timeout, non-interactive environment, combined stdout/stderr, return code, and truncation of large output.
- `system-prompt`: The system and task prompts that tell the model its purpose, that bash is its only tool, the response format, and the completion protocol.
- `cli`: The command-line entry point for running the agent on a task and optionally saving the history.

### Modified Capabilities
<!-- None: there are no existing specs in openspec/specs/. -->

## Impact

- **New code:** a `src/mini_swe/` package (agent, model adapter, environment, prompts, CLI), `pyproject.toml`, and a `tests/` suite.
- **Dependencies:** Python 3.11+ and `litellm`, so the agent can use any model provider; `pytest` for development.
- **External systems:** calls to an LLM provider API, which needs an API key in the environment. Commands run directly on the host as the current user. Sandboxing is out of scope for this change.
