## Context

The repo is empty apart from OpenSpec scaffolding. We are building a minimal software-engineering agent modeled on SWE-agent's mini-swe-agent. The model gets no tool-calling API, only one action type: a bash command written in a fenced code block in its reply. Everything else (viewing files, searching, editing, running tests) is something the model does with shell commands. The main constraint is that the code stays small enough to read in one sitting: the agent loop should be about 100 lines, and the whole package a few hundred.

## Goals / Non-Goals

**Goals:**
- A readable agent loop with a linear, append-only message history that is also the saved record of the run.
- Strict, predictable action parsing: exactly one `bash` block per reply.
- Stateless command execution, so the execution backend can later be swapped (Docker, remote sandbox) without touching the loop.
- Ways out of every kind of stall: the model can't signal completion, a command hangs, a command waits for input, or the model never finishes.
- Testability without network access or a real LLM.

**Non-Goals:**
- Sandboxing or isolation. Commands run on the host as the current user.
- Native tool or function calling, or structured-output APIs.
- A persistent or interactive shell session.
- Summarizing or compressing history to manage the context window.
- A cost limit, retries with backoff, a TUI, or batch benchmark runners such as SWE-bench. Any of these could be added later.

## Decisions

### 1. Three small components behind protocols
`Agent` depends on two `typing.Protocol`s:
- `Model.query(messages) -> str`
- `Environment.execute(command) -> {"output": str, "returncode": int}`

The concrete implementations are `LitellmModel` and `LocalEnvironment`, and tests use a `ScriptedModel` that returns canned replies. *Alternative:* abstract base classes or a plugin registry. Rejected as more structure than three components need.

### 2. Exceptions for control flow in the loop
A step can end in one of several ways. Each is an exception: `FormatError` and `ExecutionTimeoutError` are non-terminating, and `Submitted` and `LimitsExceeded` are terminating. `run()` is a `while True` loop around `step()` that catches them. Non-terminating errors append their message as a `user` message and continue. Terminating ones return `(exit_status, result)`. This keeps `step()` a straight line (query → parse → execute → check completion → observe) with no status flags. *Alternative:* returning tagged result objects, which adds branching to every call site. `ExecutionTimeoutError` is defined in environment.py. `run()` outputs a `RunResult(exit_status, result, messages)`.

### 3. Action format is exactly one fenced block tagged `bash`
The parser uses one regex to match every fenced block, capturing the language tag and body: ```` ```(\w*)\n(.*?)``` ```` with DOTALL. It counts the matches before checking the tag, so a reply with a `bash` block plus a `python` block is rejected as "multiple" rather than accepted as having one bash block. "Single command" means one action block. A block may contain `&&` chains, pipes, or a heredoc, because that is how a stateless agent does multi-step work in one action. *Alternatives:* rejecting `&&` or `;` with a shell parser (breaks legitimate chains and adds a dependency), or accepting `sh` or untagged blocks (less predictable). Strict `bash` tagging gives one clear rule to state in the prompt and the error message.

### 4. A new subprocess per command, in its own process group
`LocalEnvironment.execute` starts:

```python
proc = subprocess.Popen(command, shell=True, executable="/bin/bash", cwd=cwd,
                        env=os.environ | NONINTERACTIVE_ENV, stdin=DEVNULL,
                        stdout=PIPE, stderr=STDOUT, text=True, errors="replace",
                        start_new_session=True)
output, _ = proc.communicate(timeout=timeout)
```

On `TimeoutExpired`, it calls `os.killpg(proc.pid, SIGKILL)`, then a final `communicate()` to collect partial output, and raises `ExecutionTimeoutError`. `stderr=STDOUT` keeps output in the order it was written. `start_new_session=True` puts the command in its own process group, so the whole tree is killed. With plain `subprocess.run(timeout=...)`, only the shell is killed, and a stray `python server.py &` keeps the pipes open so the call blocks anyway. *Alternative:* a persistent shell driven by a sentinel such as `pexpect`. Rejected: it carries state between commands, needs echo markers to detect when a command ends, and stalls when the sentinel is lost. Per-command subprocesses make "command finished" mean "process exited".

### 5. Two separate stall guards, interpreting the "completion marker" requirement
The request asks for a marker that shows when execution is complete, to prevent stalls. Two different stalls are possible, and each gets its own mechanism:
- **Task-level:** the model needs an explicit way to say it's done, or the loop runs until it hits the step limit. The model runs a command whose output begins with `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`, typically `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git diff`. Detecting the marker from *output*, not from the command text, means it fires only if the command actually ran, and the rest of the output becomes the final result (the patch).
- **Command-level:** a hanging command is handled by the timeout, closed stdin, and pager environment variables, not by a sentinel. With per-command subprocesses, the process exiting is a reliable end-of-command signal.

Completion is checked on the raw output *before* truncation, so a large diff can't hide the marker.

### 6. Step limit counts model queries
`n_steps` goes up on every `query`, including replies that fail parsing. That way a model stuck producing malformed replies still stops at the limit. The limit is checked *before* each query. The default is 50, and 0 means unlimited.

### 7. Observation format
The observation is plain text with light tags that the model reads easily:

```
<returncode>N</returncode>
<output>
...
</output>
```

Output over 10,000 characters keeps the first 5,000 and last 5,000 with a `[... N characters elided ...]` notice and a suggestion to use `head`, `grep`, or `sed -n`. *Alternative:* JSON observations, which models read less fluently and which escape newlines.

### 8. Prompts as `str.format` templates in a config dataclass
`AgentConfig` is a dataclass holding `system_template`, `instance_template`, `format_error_template`, `timeout_template`, `step_limit`, `timeout`, and `output_limit`. The default templates live in `prompts.py`. We use plain `str.format` with named fields (`{task}`, `{cwd}`, `{os}`, `{error}`), with literal braces in the templates escaped as `{{ }}`. *Alternative:* Jinja2 (used by upstream mini-swe-agent), which adds a dependency for conditionals we don't need yet. It's easy to switch later because the templates are isolated in one place.

### 9. LiteLLM for model access
`LitellmModel(model_name, **kwargs)` calls `litellm.completion(model=..., messages=...)` and returns the text of the first choice. One dependency gives access to every major provider, including Anthropic, OpenAI, and local models, with no per-provider code. The model name comes from `--model`, then `MINI_SWE_MODEL`, with no hard-coded default. If neither is set, the CLI stops with a clear error. *Alternative:* a provider SDK directly, which is simpler but ties the agent to one vendor.

### 10. Package layout

```
src/mini_swe/
  __init__.py
  agent.py        # Agent, AgentConfig, exceptions, parse_action
  environment.py  # LocalEnvironment, truncation
  model.py        # Model protocol, LitellmModel
  prompts.py      # default templates
  cli.py          # argparse entry point, history saving
tests/
  test_parse.py  test_environment.py  test_agent.py  test_cli.py
```

The packaging uses `pyproject.toml` with the hatchling backend, a `mini-swe = "mini_swe.cli:main"` console script, and `pytest` as a dev extra.

## Risks / Trade-offs

- **Commands run unsandboxed on the host, so a model can delete or change files outside the repo.** → The README warns about this prominently, and the `Environment` protocol leaves room for a Docker backend in a later change. Users should run the agent in a disposable checkout.
- **The strict `bash` tag rejects otherwise-correct replies (for example ```` ```sh ````).** → The prompt and the error message state the rule exactly. Models recover after one correction, at the cost of one wasted step.
- **The model can say the marker in prose or put it in a non-first line and expect to stop.** → Detection is output-only and first-line-only, and the prompt shows the exact command to run.
- **The context window grows without limit on long runs.** → Truncating output limits growth per step, and the step limit caps total length. Summarization is a non-goal.
- **A timeout of 60 seconds is too short for some test suites.** → It's configurable through `--timeout`, and the timeout message suggests running a narrower set of tests.
- **Decoding output as text can fail on binary data.** → `errors="replace"` keeps execution from crashing.

## Open Questions

- Which model should the README document as the recommended default? This doesn't affect code, because the model is always supplied by the user.
- Should the CLI ask for confirmation before each command (a "human-in-the-loop" mode)? It's left out for now. It would fit as an `Environment` wrapper without changing the loop.
