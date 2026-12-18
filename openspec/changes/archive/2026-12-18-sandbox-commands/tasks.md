## 1. Sandbox Plumbing

- [x] 1.1 Create `src/mini_swe/sandbox.py` with the `Sandbox` protocol (`wrap(argv)`, `env`), `SandboxUnavailable`, and `create_sandbox(cwd, network, credentials, env_file)`, which picks a backend by platform and rejects unsupported ones
- [x] 1.2 Add the private temp folder: create it, resolve its real path, set `TMPDIR` and the cache variables, and provide cleanup
- [x] 1.3 Add `sandbox: Sandbox | None = None` to `LocalEnvironment`, run `["/bin/bash", "-c", command]` through `wrap`, merge `sandbox.env`, and confirm the existing suite still passes
- [x] 1.4 Add the start-up check (run `true` in the sandbox) and the check that rejects the home folder, any folder containing it, and any folder inside a credential location
- [x] 1.5 Add the credential location list as a constant, with a function that returns the existing entries as paths and real paths, including `XDG_CONFIG_HOME`. Set `GIT_TERMINAL_PROMPT=0` for sandboxed commands, and remove `SSH_AUTH_SOCK` unless credentials are allowed

## 2. macOS Backend

- [x] 2.1 Implement `SeatbeltSandbox` with real paths passed as `-D` parameters: write rules, env file, credential locations, Keychain, signals, Unix sockets, Apple events, job creation, LaunchServices, and the optional network block. With credentials allowed, drop the Keychain rule, make the locations read-only, and allow the SSH agent socket
- [x] 2.2 Add the `.git/hooks`, `.git/config` and `.git` rename rules when `.git` is a directory at start-up
- [x] 2.3 Check by hand, with a time limit on each command, that `osascript` and `open` can't start or control an app from the sandbox. Adjust the profile if they can, and record the result in `design.md`
- [x] 2.4 Ask the user to confirm that `git ls-remote` on one of their private HTTPS repositories fails quickly in the sandbox by default and works with `--read-credentials`, and record the result in `design.md`

## 3. Linux Backend

- [x] 3.1 Implement `BubblewrapSandbox`: read-only root, empty `/tmp` and `/run`, writable folders, DNS mount, hidden env file and credential locations, git protection, PID and IPC namespaces, read-only credential locations and the SSH agent socket when credentials are allowed, and `--unshare-net` for `--no-network`
- [x] 3.2 Add tests of the generated `bwrap` arguments that run on any platform, including mount order when the working folder is under `/tmp`

## 4. CLI and Prompt

- [x] 4.1 Add `--no-sandbox`, `--no-network` and `--read-credentials`, reject `--no-sandbox` with `--no-network`, build the sandbox before the model, report `SandboxUnavailable` through `parser.error`, print the status line, and always remove the temp folder
- [x] 4.2 Add a sandbox section to the system prompt, rendered only when the sandbox is on: writable locations, installing inside the folder, credential status, `mktemp "$TMPDIR/x.XXXX"`, network status, and not working around denials. Render the background-job advice only where it works
- [x] 4.3 Remove "commands run unsandboxed" from the `--help` description and describe the new default

## 5. Tests and Verification

- [x] 5.1 Write `tests/test_sandbox.py`, skipped where no sandbox is available, with a test for each scenario in the `sandbox` spec. Use a local server instead of the internet for network tests, and a fake home folder with fake credentials, never the real ones. For the Keychain, check only that lookups are refused
- [x] 5.2 Extend the CLI and prompt tests: sandbox on by default, `--no-sandbox`, conflicting flags, unavailable sandbox exits before the model is built, status line, temp folder removed after success and Ctrl-C, and the prompt with and without the sandbox
- [x] 5.3 Update the existing env-file leak test to use `--no-sandbox`, add a sandboxed version that also tries `base64`, then run the full suite
- [x] 5.5 Repeat the live smoke test on macOS with the sandbox on and confirm the agent fixes the bug and submits

## 6. Documentation

- [x] 6.1 Update the README: replace the unsandboxed warning, and add a Sandbox section covering the rules, all three flags, Linux setup, the blocked credentials and the risk of `--read-credentials`, what is not protected (other readable files plus network, code run later), and common failures with their fixes

## Dropped

Task 5.4, running the suite on real Linux, was dropped on 2026-12-18 because no Linux machine is available. The Linux backend has only been checked through its generated `bwrap` arguments, and the README keeps its "experimental" label.
