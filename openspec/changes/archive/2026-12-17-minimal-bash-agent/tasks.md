## 1. Project Setup

- [x] 1.1 Create `pyproject.toml` (hatchling backend, Python >=3.11, `litellm` dependency, `pytest` dev extra, `mini-swe = "mini_swe.cli:main"` console script)
- [x] 1.2 Create the `src/mini_swe/` package with an empty `__init__.py` and module stubs: `agent.py`, `environment.py`, `model.py`, `prompts.py`, `cli.py`
- [x] 1.3 Create the `tests/` directory and confirm `pip install -e ".[dev]"` and `pytest` run (no tests yet)

## 2. Action Parsing

- [x] 2.1 Define the exception types in `agent.py`: `FormatError`, `ExecutionTimeoutError` (non-terminating), `Submitted`, `LimitsExceeded` (terminating)
- [x] 2.2 Implement `parse_action(reply) -> str`: match all fenced blocks with their language tag, and reject zero blocks, more than one block, a non-`bash` or untagged block, or an empty block, each with a specific error message
- [x] 2.3 Write `tests/test_parse.py` covering every action-parsing scenario: valid, multi-line heredoc, `&&` chain, prose only, two bash blocks, bash plus python, python only, untagged, empty

## 3. Command Execution

- [x] 3.1 Implement `LocalEnvironment(cwd, timeout, output_limit)` with `execute(command)` using `Popen` (`/bin/bash`, `stdin=DEVNULL`, `stderr=STDOUT`, `start_new_session=True`, `errors="replace"`) and the non-interactive environment variables
- [x] 3.2 On timeout, kill the process group, collect partial output, and raise `ExecutionTimeoutError` carrying that output
- [x] 3.3 Implement `truncate_output(text, limit)`, which keeps the head and tail with an elided-characters notice and a suggestion to use a narrower command
- [x] 3.4 Write `tests/test_environment.py`: `cd` and `export` don't persist, bash-only syntax works, stderr and return code are captured, `sleep` times out quickly, a background child is killed, `read` gets EOF, the pager is disabled, truncation does and doesn't apply

## 4. Prompts

- [x] 4.1 Write `SYSTEM_TEMPLATE` in `prompts.py`: purpose, bash as the only tool, the one-block format with an example reply, the stateless execution rules, no interactive programs, the timeout, tips for viewing and editing files with shell commands, and the exact completion command
- [x] 4.2 Write `INSTANCE_TEMPLATE` (`{task}`, `{cwd}`, `{os}`), `FORMAT_ERROR_TEMPLATE` (`{error}` plus a restatement of the format), `TIMEOUT_TEMPLATE` (`{timeout}`, `{output}`), and `OBSERVATION_TEMPLATE` (`{returncode}`, `{output}`)
- [x] 4.3 Add a test that the example reply in `SYSTEM_TEMPLATE` passes `parse_action` and that the marker string appears in the prompt

## 5. Model Adapter

- [x] 5.1 Define the `Model` protocol (`query(messages) -> str`) in `model.py`
- [x] 5.2 Implement `LitellmModel(model_name, **kwargs)` that calls `litellm.completion` and returns the first choice's text
- [x] 5.3 Add `ScriptedModel(replies)` under `tests/` that returns canned replies in order and records the messages it received

## 6. Agent Loop

- [x] 6.1 Implement `AgentConfig` as a dataclass with the templates, `step_limit=50`, `timeout=60`, and `output_limit=10_000`
- [x] 6.2 Implement `Agent(model, env, config)` with `messages`, `n_steps`, and `add_message(role, content)`
- [x] 6.3 Implement `step()`: check the step limit (0 means unlimited), query the model, append the reply, parse the action, execute it, check the first line of the untruncated output for `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` and raise `Submitted` with the rest, otherwise append the formatted, truncated observation
- [x] 6.4 Implement `run(task) -> (exit_status, result)`: render the system and task messages, loop over `step()`, append messages for `FormatError` and `ExecutionTimeoutError` and continue, return on `Submitted` or `LimitsExceeded`
- [x] 6.5 Add an optional `on_message` callback hook so the CLI can print messages as they are appended
- [x] 6.6 Write `tests/test_agent.py` using `ScriptedModel` and a real `LocalEnvironment` on a temp dir: history starts with 2 messages, a normal step appends reply and observation, a format error appends a correction and runs nothing, a timeout appends a timeout message, the step limit stops at N queries, format errors count toward the limit, submission returns `Submitted` with the trailing output, a marker on a non-first line doesn't submit, a custom system template is used

## 7. CLI

- [x] 7.1 Implement the `argparse` entry point in `cli.py`: positional `task`, `--model` (falls back to `MINI_SWE_MODEL`, error if neither is set), `--step-limit`, `--timeout`, `--cwd`, `--output`
- [x] 7.2 Print each message through the `on_message` hook, and print the exit status and result at the end
- [x] 7.3 Write the `{exit_status, result, messages}` JSON to `--output` in a `finally` block, recording `Interrupted` on `KeyboardInterrupt`
- [x] 7.4 Write `tests/test_cli.py`: a missing task exits non-zero, a missing model exits with an error, `--output` writes the expected keys (with the model patched to `ScriptedModel`)

## 8. Docs and Verification

- [x] 8.1 Write `README.md`: what the agent is, install, usage, how the completion marker works, and a prominent warning that commands run unsandboxed on the host
- [x] 8.2 Run the full test suite and fix failures
- [x] 8.3 Manual smoke test: run `mini-swe` against a real model on a tiny scratch repo with a failing test, and confirm it fixes the test and submits
