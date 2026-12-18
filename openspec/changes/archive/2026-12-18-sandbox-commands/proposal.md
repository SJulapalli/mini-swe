## Why

Agent commands run directly on the host as the user, so one bad command can delete or change anything the user can. mini-swe should be safe to point at a project by default: the agent's changes stay in the working folder, and giving it the whole machine is a deliberate choice.

## What Changes

- **BREAKING**: `mini-swe` runs every agent command in an OS-level sandbox by default: `sandbox-exec` on macOS, `bwrap` (bubblewrap) on Linux. Commands can write only to the working folder and to a private temp folder that is deleted when the run ends.
- Add `--no-sandbox` to run commands directly on the host, as today.
- Network access stays on inside the sandbox. Add `--no-network` to block it for a run.
- Block the routes around the write rule that the sandbox can reach: host control sockets (Docker, tmux, editors), signals to host processes, and on macOS, launching or scripting other apps.
- Keep an existing repository's `.git/hooks` and `.git/config` read-only, since anything planted there would run later outside the sandbox.
- Make well-known credential locations unreadable to sandboxed commands: folders such as `~/.ssh`, `~/.aws` and `~/.config/gh`, and files such as `~/.netrc`. The macOS Keychain and the SSH agent are blocked too.
- Add `--read-credentials` to make all of those available for a run, for example to fetch from or push to a private repository. They stay read-only.
- Leave mini-swe's own config folder off that list. Only the env file inside it is unreadable to commands; mini-swe itself still loads it as before.
- Refuse to start, with a message naming the fix, if the sandbox can't be used. mini-swe never falls back silently to running unsandboxed.
- Tell the model about the sandbox's rules in the system prompt, and print the sandbox status at start-up.

## Capabilities

### New Capabilities
- `sandbox`: What sandboxed commands can and cannot write, read and reach; the private temp folder; start-up checks; and failing closed when no sandbox is available.

### Modified Capabilities
- `cli`: The run options gain `--no-sandbox`, `--no-network` and `--read-credentials`.
- `env-file`: The scenario for an agent reading the env file now depends on whether the sandbox is on.
- `system-prompt`: The system prompt describes the sandbox when it is on.

## Impact

- **Code:** a new `src/mini_swe/sandbox.py`. `LocalEnvironment` accepts a sandbox, `cli.py` builds it and handles the flags, and `prompts.py` and `agent.py` gain a sandbox section.
- **Dependencies:** no new Python packages. macOS needs nothing installed. Linux needs `bwrap`. Other platforms must use `--no-sandbox`.
- **Existing workflows that change:** private repositories, git over SSH and tools that log in with a blocked credential all fail unless `--read-credentials` or `--no-sandbox` is passed. Global installs, writes to `/tmp` or the home folder, `git config`, and `git add` or `git commit` when the working folder is a subfolder of the repository all fail unless `--no-sandbox` is passed.
