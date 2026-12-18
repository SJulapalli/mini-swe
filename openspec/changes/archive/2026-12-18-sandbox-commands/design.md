## Context

`LocalEnvironment.execute` starts each agent command as `/bin/bash -c <command>` on the host, with the user's full permissions. The user wants commands sandboxed by default, with changes saved only in the working folder and a flag to turn this off. They chose an OS-level sandbox over Docker, and network access on by default. They use git only over HTTPS. They asked for credentials to be blocked by default, the Keychain included, with one flag to allow them, and for mini-swe's own config folder to be left off the block list.

Development is on macOS 26.5 (arm64), where the macOS rules below were probed with real commands. The Linux design has **not** been run yet, because no Linux environment was available.

What the macOS probes showed:

| Probe | Result |
|---|---|
| Write outside the folder, directly or through a symlink | Blocked |
| git add, commit, new branch; venv plus `pip install`; pytest; HTTPS | Work |
| Connect to a host Unix socket with only write rules | **Succeeds**, so it needs its own rule |
| The same with the socket rule | Blocked, and DNS and HTTPS still work |
| Kill a host process | Blocked, and killing the command's own child works |
| Write `.git/hooks` or `.git/config`, or rename `.git` | Blocked |
| `mktemp` with no arguments | Fails, because macOS ignores `TMPDIR` there. `mktemp "$TMPDIR/x.XXXX"` works |
| `git add` when the working folder is a subfolder of the repository | Fails, because `.git` is outside. `git diff` works |
| A sandbox started inside another sandbox | Refused by macOS |
| Read a blocked folder or file, directly, with `cp`, or through a symlink | Blocked |
| Public HTTPS git, `npm view` and `curl` with `~/.ssh`, `~/.config/gh`, `~/.netrc`, `~/.npmrc` and `~/.git-credentials` blocked | Work |
| Keychain lookup of an existing GitHub login (exit codes only) | Found with no Keychain rule, not found with it |
| git's Keychain helper with the Keychain rule | Fails at once, with no prompt |
| Public HTTPS git, `curl`, `npm view`, venv plus `pip install`, local commit with the Keychain rule | Work |
| Hard link to an outside, credential or env file; other spellings of a blocked path (`.SSH`, `/System/Volumes/Data/...`) | Blocked |
| `defaults write`, `launchctl bootstrap` of a job, clipboard | Blocked |
| `open` with the LaunchServices lookups denied, as first planned | **Launched the app outside the sandbox** when given a full path |
| `open` by path, name or bundle ID, and a self-made app, with `(deny lsopen)` | Blocked |
| AppleScript to Finder | Blocked. It hung with the LaunchServices rule, and fails in 0.2 s with `lsopen` |
| `git ls-remote` on a private HTTPS repository (run by the user) | Fails by default, works with `--read-credentials` |
| Live run with the sandbox on | The agent fixed the bug and submitted |
| Start-up cost | About 8 ms per command |

## Goals / Non-Goals

**Goals:**
- Mistakes by the agent can't change anything outside the working folder.
- The project's installed tools work without setup.
- The sandbox is never off unless the user asked for that.

**Non-Goals:**
- Protecting files inside the working folder. Git is the undo mechanism there.
- Containing hostile code that exploits the kernel or the sandbox itself. That needs a VM.
- Hiding host files other than known credential locations, or stopping a command from sending data it can read over the network.
- Docker or remote backends, per-domain network rules, CPU or memory limits, and Windows.

## Decisions

### 1. OS-level sandbox instead of Docker
`sandbox-exec` on macOS and `bwrap` on Linux restrict ordinary host processes, so the user's Python, git and virtual environments work unchanged. *Alternative:* Docker, which would also hide host files. Rejected by the user's choice: it needs a running daemon and an image with each project's tools, and macOS virtual environments don't work in a Linux container.

### 2. A sandbox wraps the argument list
A new `sandbox.py` defines a small protocol: `wrap(argv) -> argv` and `env`, a dict of extra variables. `SeatbeltSandbox` and `BubblewrapSandbox` implement it, and `create_sandbox(cwd, network, credentials, env_file)` picks one by platform. `LocalEnvironment` takes `sandbox=None` and runs `sandbox.wrap(["/bin/bash", "-c", command])`. Timeouts, process-group kill, hidden variables and redaction stay as they are.

The default-on behavior lives in `cli.py`. Code that builds `LocalEnvironment` directly gets no sandbox unless it passes one, which the docstring will state. *Alternative:* a separate `SandboxedEnvironment` class. Rejected because it would duplicate the timeout and redaction code.

### 3. macOS: allow by default, then deny specific operations
The profile starts from `(allow default)` and then:
- denies `file-write*` except the working folder, the temp folder and standard devices;
- denies reading and writing the env file and the credential locations;
- denies the Keychain: lookups of `com.apple.SecurityServer`, `com.apple.securityd`, `com.apple.securityd.xpc` and `com.apple.secd`, and access to `~/Library/Keychains`;
- denies signals except to processes in the same sandbox;
- denies outbound Unix sockets except DNS (`mDNSResponder`) and sockets in the two writable folders, which also blocks the SSH agent;
- denies Apple events, job creation, launching apps (`lsopen`), writing preferences through the system's preferences service, and the clipboard, which may hold a password;
- with `--no-network`, denies `network*` except Unix sockets in the two writable folders, which Python's `multiprocessing` needs.

Paths are passed as `-D` parameters, never pasted into the profile, and are resolved with `realpath` first, because the sandbox matches real paths (`/private/var`, not `/var`). *Alternative:* deny by default. It is stricter, but every toolchain then needs its own list of exceptions.

### 4. Linux: a read-only view of the host
`bwrap` mounts `/` read-only, then puts an empty `/tmp` and `/run` on top, then mounts the working folder and temp folder writable. It uses new PID and IPC namespaces, plus `--die-with-parent`. `/run/systemd/resolve` is mounted back for DNS. Existing credential folders are covered with an empty `tmpfs`, and credential files and the env file with `/dev/null`. `--no-network` adds `--unshare-net`.

With a new PID namespace, background processes end when the command does, so the prompt's advice to run long jobs in the background is rendered only where it works.

### 5. Protect `.git/hooks` and `.git/config`
Hooks, and settings such as `core.hooksPath`, run programs the next time the user runs git, outside the sandbox. If `.git` is a directory at start-up, both paths are read-only and `.git` can't be moved. On macOS `.git/commondir` is protected too, because it can point git at another folder's hooks. The cost is that `git config`, `git remote add` and setting an upstream fail. If there is no `.git` at start-up the rule is left out, because it would break `git init`.

### 6. A private temp folder per run
`tempfile.mkdtemp()` creates it and `cli.main` removes it in a `finally` block. `TMPDIR`, `XDG_CACHE_HOME`, `PIP_CACHE_DIR`, `UV_CACHE_DIR`, `npm_config_cache` and `GOCACHE` point into it, because their default locations are no longer writable. The host's `/tmp` is not writable on macOS. The prompt tells the model to use `$TMPDIR` and to give `mktemp` an explicit path.

### 7. Fail closed, checked once at start-up
Before the model is queried, mini-swe runs `true` in the sandbox. This catches a missing `bwrap`, Linux systems that disable user namespaces, and being run inside another sandbox. Any failure exits with the cause and mentions `--no-sandbox`. mini-swe also refuses a working folder that is the home folder or contains it, since that would leave files like `~/.zshrc` writable.

### 8. Flags only, no environment setting
`--no-sandbox` and `--read-credentials` have no `MINI_SWE_*` equivalent, so a forgotten line in the env file can't weaken the sandbox for good. Combining `--no-sandbox` with `--no-network` is an error rather than a silently ignored flag.

### 9. Credentials blocked by default, with one flag to allow them
The list in the `sandbox` spec is a constant in `sandbox.py`, with one entry per well-known location. The real path of each is blocked, since dotfile managers often make `~/.ssh` a symlink and both sandboxes check the real path. Entries under `.config` are also blocked under `XDG_CONFIG_HOME` when that is set. `SSH_AUTH_SOCK` is removed from the command's environment, so SSH fails at once instead of trying an agent it can't reach. So are `GIT_ASKPASS` and `SSH_ASKPASS`, which editors set to supply the user's git login.

mini-swe's config folder is deliberately not on the list. The env file inside it keeps its own block, which doesn't affect mini-swe, because mini-swe loads the file itself outside the sandbox.

`--read-credentials` lifts the read block on the locations, the Keychain and the SSH agent together. One flag is enough because a task that needs a login usually just needs "my normal logins", and the user shouldn't have to know which store holds them. Writes to the locations stay denied, and so does the env file, since no task needs mini-swe's own API key. The flag can be combined with `--no-network`, which lets commands read credentials but not send them.

With credentials blocked, a private `https://` fetch must fail fast instead of waiting for a password, so sandboxed commands also get `GIT_TERMINAL_PROMPT=0`.

On Linux, `--read-credentials` covers the locations and the SSH agent, but not desktop keyrings. Those are reached over D-Bus, which would also let a command start processes outside the sandbox.

*Alternatives:* a separate flag for each credential store, rejected as more to remember for little gain. Or block the whole home folder and allow only what tools need. It is stricter, but Python, Node and Rust version managers all live there, so each would need an exception.

### 10. Saving the history can't be redirected
mini-swe writes the `--output` file itself, outside the sandbox. The agent could replace that file with a link to, say, `~/.zshrc`. The path is therefore resolved before the run, and if it leads somewhere else afterwards, mini-swe reports an error and doesn't write it.

## Risks / Trade-offs

- **[With `--read-credentials`, a command can read any stored login and send it out]** → It is off by default, the status line shows when it is on, and the README explains the risk. Redaction doesn't cover these values.
- **[Private repositories fail by default]** → The prompt tells the model why, so it doesn't retry, and the README points to `--read-credentials`.
- **[Other private files are still readable: documents, browser data, and credentials in locations not on the list]** → The README says the list covers well-known locations only. `--no-network` closes the network route.
- **[Credentials exported in the shell, such as `GITHUB_TOKEN`, still reach commands]** → Unchanged, and already documented as the way to give commands a credential on purpose.
- **[Tools that log in with a blocked file fail, such as private npm or PyPI registries]** → The README lists the locations and points to `--read-credentials`.
- **[Apple describes `sandbox-exec` as deprecated]** → It works on macOS 26.5. If it disappears, the start-up check fails closed, and the protocol leaves room for another backend.
- **[The macOS profile blocks known routes, not every possible one]** → It starts from "allow", so a system service nobody thought of could still act for a command. It guards against mistakes and simple escapes, not a determined attacker.
- **[Git hooks of submodules, and `.git/commondir` on Linux, are not protected]** → Reviewing changes before running git is the fallback.
- **[The Linux backend is untested]** → No Linux machine is available, so testing it was dropped from this change. Only the generated arguments are tested, and the README calls it experimental. The start-up check still refuses to run if `bwrap` doesn't work.
- **[On Linux with network on, some sockets stay reachable: abstract ones, and any outside `/run` and `/tmp`]** → `--no-network` closes the abstract ones. The README notes the rest.
- **[An env file inside a subfolder of the working folder could be exposed by renaming that subfolder on macOS]** → The default location is outside any project. Redaction still applies.
- **[Code the agent writes in the working folder runs unsandboxed when the user runs it]** → This can't be avoided. The README advises reviewing the diff first.
- **[Tasks that need global installs or a subfolder of a repository now fail]** → The error reaches the model, the prompt explains the limits, and the README covers using the repository root or `--no-sandbox`.

## Migration Plan

Existing users get the sandbox on their next run. `--no-sandbox` restores the old behavior. There is no stored state to migrate.

## Open Questions

None.
