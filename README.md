# mini-swe

A minimal coding agent whose **only tool is bash**. The model reads a task, replies with
one bash command, sees its output, and repeats until it signals it is done. Viewing,
searching, and editing files are all just shell commands.

Commands run in a **sandbox** by default: they can change files only in the working folder,
and can't read your stored credentials. See [Sandbox](#sandbox) for what that does and
doesn't protect.

> [!WARNING]
> `--no-sandbox` runs commands directly on your machine, as you. The agent can then delete
> or modify anything you can.

## Install

```bash
uv venv && uv pip install -e ".[dev]"   # or: pip install -e ".[dev]"
```

## Usage

Put your model and API key in mini-swe's env file once:

```bash
mkdir -p ~/.config/mini-swe
cp .env.example ~/.config/mini-swe/.env   # then edit: set MINI_SWE_MODEL and your API key
```

Then run it from any repository:

```bash
cd path/to/repo
mini-swe "Fix the failing test in tests/test_utils.py" --output run.json
```

| Option         | Default                                    | Meaning                                        |
| -------------- | ------------------------------------------ | ---------------------------------------------- |
| `--model`      | `$MINI_SWE_MODEL`                          | LiteLLM model name (required one way or other) |
| `--step-limit` | `$MINI_SWE_STEP_LIMIT`, else `50`          | Max model queries per run; `0` = unlimited     |
| `--timeout`    | `$MINI_SWE_TIMEOUT`, else `60`             | Seconds before a command is killed             |
| `--env-file`   | `$MINI_SWE_ENV_FILE`, else the default path | Env file to load (see below)                   |
| `--cwd`        | current directory                          | Where commands run                             |
| `--no-sandbox` | off                                        | Run commands directly on your machine          |
| `--no-network` | off                                        | Block network access inside the sandbox        |
| `--read-credentials` | off                                  | Let sandboxed commands read your stored logins |
| `--output`     | none                                       | Save `{exit_status, result, messages}` as JSON |

The exit code is `0` if the agent submitted, `1` if it hit the step limit, and `130` if interrupted.

## Configuration

mini-swe reads one dotenv file: `--env-file`, else `$MINI_SWE_ENV_FILE`, else
`$XDG_CONFIG_HOME/mini-swe/.env`, else `~/.config/mini-swe/.env`. A missing default file
is fine, but a missing file you named explicitly is an error. It **never** reads the `.env`
of the repository you run it in, because that file belongs to the project, not to mini-swe.

- **Precedence:** command-line flag > env file > shell > built-in default. The file
  deliberately wins over the shell, so a stale `export`ed key cannot shadow it. On start-up
  mini-swe prints the file's path and the variable names it set (never their values).
  Use `--env-file /dev/null` to ignore the file for one run.
- **Hidden from the agent:** every variable from the file is removed from the environment
  of the agent's commands, and secret values (8+ characters, except `MINI_SWE_*`
  settings) are replaced with `[REDACTED]` in command output before the model, the history,
  or `--output` ever see them. Redaction only catches exact matches. In the sandbox,
  commands can't read the file at all.
- **Credentials that commands need** (for example `GITHUB_TOKEN` for `gh`, or a package
  registry token) must stay in your shell, not in this file, since commands can't see
  the file's variables.

## Sandbox

mini-swe uses the sandbox built into the operating system, so your installed Python, git and
virtual environments work as usual. If it can't start, mini-swe stops with an error. It never
falls back to running without one.

| | In the sandbox |
|---|---|
| Working folder | Readable and writable, except `.git/hooks` and `.git/config` |
| Temp files | A private folder, `$TMPDIR`, deleted after the run |
| Other files | Read-only |
| Stored credentials | Blocked. `--read-credentials` makes them read-only |
| mini-swe's env file | Always blocked |
| Network | Allowed. `--no-network` blocks it, including `localhost` |
| Other processes, Docker, opening apps | Blocked |

**Stored credentials** means the macOS Keychain, the SSH agent, and these locations in your
home folder: `.ssh`, `.aws`, `.azure`, `.gnupg`, `.kube`, `.docker`, `.terraform.d`, `gcloud`,
`gh`, `op` and `git/credentials` under `.config`, `.netrc`, `.git-credentials`, `.npmrc`,
`.pypirc`, `.cargo/credentials.toml` and `.gem/credentials`.

**macOS** needs no setup. **Linux** needs `bwrap` (`apt install bubblewrap` or similar), and
support is experimental: it has not been tested on a real Linux machine yet. On Linux,
`/tmp` and `/run` are hidden, and background processes stop when their command ends. On
other systems, use `--no-sandbox`.

### What it doesn't protect

- **Files in the working folder.** Commit your work first, so you can undo changes.
- **Other readable files.** Commands can read files that aren't listed above and send them
  over the network. Use `--no-network` if that matters. With `--read-credentials`, the same
  goes for your logins.
- **Variables exported in your shell**, such as `GITHUB_TOKEN`. Commands still see them.
- **Code you run afterwards.** Anything the agent wrote runs with your full permissions when
  you run it. Review the diff first.

### When something is blocked

| Failure | Fix |
|---|---|
| Private repository or registry can't be reached | `--read-credentials` |
| `git add` or `git commit` fails | Run mini-swe from the root of the repository, not a subfolder |
| `git config` or `git remote add` fails | Run it yourself, or use `--no-sandbox` |
| A global install fails | Install into a virtual environment in the project |
| "includes your whole home folder" | Choose a project folder with `--cwd` |

## How it works

```
messages = [system prompt, task]
loop:
    reply   = model(messages)            # must contain exactly one ```bash block
    command = parse(reply)               # else: append a format error, try again
    output  = run in a fresh, sandboxed bash subprocess (timeout, stdin closed, no pager)
    if output starts with COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT: stop, return the rest
    messages += [reply, output]
```

- **One action per reply.** A reply with zero blocks, several blocks, or a block not tagged
  `bash` is rejected and nothing runs. One block may still chain steps with `&&` or a heredoc.
- **Stateless execution.** Each command is a new `bash` process, so `cd` and `export` do
  not carry over. The model is told to write `cd dir && cmd`.
- **Completion marker.** The agent finishes by running
  `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git diff`. Everything after the marker
  line becomes the result, typically the patch.
- **No stalls.** Hanging commands are killed (with their whole process group) after the
  timeout, stdin is closed, pagers are disabled, and the step limit caps the run.

## Layout

```
src/mini_swe/agent.py        Agent loop, AgentConfig, parse_action
src/mini_swe/environment.py  LocalEnvironment (subprocess execution), truncation
src/mini_swe/sandbox.py      macOS and Linux sandboxes
src/mini_swe/config.py       Env file and settings
src/mini_swe/model.py        Model protocol, LitellmModel
src/mini_swe/prompts.py      Default prompt templates
src/mini_swe/cli.py          mini-swe command
```

Run the tests with `pytest`. On Linux, use `pytest --basetemp=$HOME/.mini-swe-tests`, because
the sandbox hides `/tmp`, where pytest keeps its files by default.
