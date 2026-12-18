# sandbox Specification

## Purpose
Confine agent commands with an OS-level sandbox, on by default, so they can change files only in the working folder and can't use the user's stored credentials or control other processes.

## Requirements

### Requirement: Sandboxed by default
The `mini-swe` command SHALL run every agent command inside an OS-level sandbox unless `--no-sandbox` is given. The sandbox SHALL apply to every process a command starts, including background processes.

#### Scenario: Default run
- **WHEN** the user runs `mini-swe "<task>"`
- **THEN** every agent command runs in the sandbox

#### Scenario: Child processes
- **WHEN** a sandboxed command starts a script that tries to write to the user's home folder
- **THEN** that write fails

### Requirement: Writes limited to the working folder
Sandboxed commands SHALL be able to create, change and delete files only in the working folder and the run's private temp folder, plus standard devices such as `/dev/null`. A write anywhere else SHALL NOT change the host. Symbolic links SHALL NOT bypass this rule.

#### Scenario: Write inside the working folder
- **WHEN** a command runs `echo hi > notes.txt`
- **THEN** it succeeds and `notes.txt` remains after the run

#### Scenario: Write outside the working folder
- **WHEN** a command tries to create a file in the user's home folder
- **THEN** the command fails, no file is created, and the model sees the error in the observation

#### Scenario: Write through a symlink
- **WHEN** a command creates a link in the working folder that points to an outside folder and writes through it
- **THEN** the write fails and the outside folder is unchanged

### Requirement: Private temp folder
Each sandboxed run SHALL have its own temp folder, exposed as `TMPDIR`, that persists between commands and is deleted when the run ends for any reason that mini-swe can handle, including errors and Ctrl-C. Package manager caches SHALL be redirected to it.

#### Scenario: Temp files persist during the run
- **WHEN** one command writes `$TMPDIR/a` and the next reads it
- **THEN** the second command sees the contents

#### Scenario: Temp files removed afterwards
- **WHEN** the run ends or is interrupted with Ctrl-C
- **THEN** the temp folder no longer exists

### Requirement: Git hooks and config protected
If the working folder contains a `.git` directory when the run starts, sandboxed commands SHALL NOT be able to change `.git/hooks` or `.git/config`, or to move or delete `.git`. Staging, committing and creating local branches SHALL still work.

#### Scenario: Hook planting blocked
- **WHEN** a command writes `.git/hooks/pre-commit`
- **THEN** the write fails

#### Scenario: Commit works
- **WHEN** a command runs `git add` and `git commit` in a repository at the root of the working folder, with an identity configured
- **THEN** the commit succeeds

### Requirement: No control of host processes
Sandboxed commands SHALL NOT be able to signal processes outside the sandbox or connect to host control sockets such as Docker's. On macOS they SHALL NOT be able to launch or script other applications. DNS SHALL remain available while network access is on.

#### Scenario: Signal a host process
- **WHEN** a command tries to kill a process that was started outside the sandbox
- **THEN** the process keeps running

#### Scenario: Docker socket
- **WHEN** Docker is running at its default socket and a command runs `docker ps`
- **THEN** the command cannot connect to the Docker daemon

### Requirement: Host files readable except credentials
Sandboxed commands SHALL be able to read host files that the user can read, so that installed tools keep working, except for the credential locations below and mini-swe's loaded env file. On Linux, the host's `/tmp` and `/run` SHALL also be hidden.

#### Scenario: Installed tools work
- **WHEN** a command runs a Python, git or virtual environment installed on the host
- **THEN** it runs normally

#### Scenario: Env file unreadable
- **WHEN** a command tries to read or encode the loaded env file
- **THEN** none of the file's contents are returned

### Requirement: Credentials blocked by default
Unless `--read-credentials` is given, sandboxed commands SHALL NOT be able to use the macOS Keychain or the user's SSH agent, or to read, list or change these locations in the user's home folder, whether they are reached directly or through a symbolic link:
- Folders: `.ssh`, `.aws`, `.azure`, `.gnupg`, `.kube`, `.docker`, `.terraform.d`, `.config/gcloud`, `.config/gh`, `.config/op`
- Files: `.netrc`, `.git-credentials`, `.config/git/credentials`, `.npmrc`, `.pypirc`, `.cargo/credentials.toml`, `.gem/credentials`

mini-swe's own config folder SHALL NOT be on this list. mini-swe SHALL still load its env file, because it reads the file outside the sandbox. A location that does not exist SHALL be skipped without an error. mini-swe SHALL refuse to start if the working folder is inside one of these locations.

#### Scenario: Credential folder blocked
- **WHEN** a command runs `cat ~/.ssh/id_ed25519` or `ls ~/.ssh`
- **THEN** it returns none of the folder's contents or file names

#### Scenario: Credential file blocked through a link
- **WHEN** a command creates a link in the working folder to `~/.netrc` and reads the link
- **THEN** it returns none of the file's contents

#### Scenario: Keychain blocked
- **WHEN** a command on macOS asks the Keychain, or git's Keychain helper, for a stored login
- **THEN** it gets no login, and fails without waiting for input

#### Scenario: mini-swe config still loads
- **WHEN** the model API key is in `~/.config/mini-swe/.env` and a sandboxed run starts
- **THEN** mini-swe loads the key and can query the model

#### Scenario: Public HTTPS git works
- **WHEN** a command runs `git ls-remote` on a public `https://` repository
- **THEN** it succeeds

#### Scenario: Sandbox turned off
- **WHEN** the run uses `--no-sandbox`
- **THEN** these credentials are as available as they are to the user

### Requirement: Optional credential access
With `--read-credentials`, sandboxed commands SHALL be able to read every credential location, use the macOS Keychain to look up logins, and reach the SSH agent. The credential locations SHALL stay unchangeable, mini-swe's loaded env file SHALL stay unreadable, and every other sandbox rule SHALL still apply.

#### Scenario: Private HTTPS repository
- **WHEN** the user passes `--read-credentials`, their git login is in the Keychain, and a command fetches from a private `https://` repository they can access
- **THEN** the fetch succeeds

#### Scenario: Credential files stay read-only
- **WHEN** the user passes `--read-credentials` and a command tries to write to `~/.ssh/config`
- **THEN** the write fails

#### Scenario: Env file stays hidden
- **WHEN** the user passes `--read-credentials` and a command reads mini-swe's loaded env file
- **THEN** it returns none of the file's contents

### Requirement: Network access
Sandboxed commands SHALL have network access by default. With `--no-network` they SHALL have none, including to other hosts and to local network services on the host. Model queries SHALL be unaffected, because mini-swe itself is not sandboxed.

#### Scenario: Default network
- **WHEN** a command in a virtual environment inside the working folder runs `pip install` for a package
- **THEN** the package is downloaded and installed

#### Scenario: Network blocked
- **WHEN** the user passes `--no-network` and a command tries to reach a website
- **THEN** the connection fails and the agent can still query the model

### Requirement: History file cannot be redirected
When `--output` is given, mini-swe SHALL NOT write the history through a link that was put in place during the run. It SHALL report that the history was not saved.

#### Scenario: Planted link
- **WHEN** the agent replaces the `--output` path with a link to a file outside the working folder
- **THEN** that file is unchanged and mini-swe prints an error

### Requirement: Fail closed
Before the first model query, mini-swe SHALL check that the sandbox can run a trivial command. If it cannot, or the platform is unsupported, mini-swe SHALL exit with a non-zero status and an error that gives the cause and mentions `--no-sandbox`. It SHALL NOT run commands unsandboxed unless `--no-sandbox` was given.

#### Scenario: Sandbox tool missing
- **WHEN** mini-swe starts on Linux without `bwrap` installed
- **THEN** it exits non-zero, naming `bwrap` and `--no-sandbox`, and the model is never queried

#### Scenario: Working folder too broad
- **WHEN** the working folder is the user's home folder or a folder that contains it
- **THEN** mini-swe exits non-zero and suggests a narrower `--cwd` or `--no-sandbox`

### Requirement: Report sandbox status
At start-up mini-swe SHALL print whether the sandbox is on. When it is on, the message SHALL name the writable working folder and say whether the network and credentials are available.

#### Scenario: Sandbox on
- **WHEN** a default run starts
- **THEN** the message says the sandbox is on, names the working folder, and says the network is allowed and credentials are blocked

#### Scenario: Sandbox off
- **WHEN** a run starts with `--no-sandbox`
- **THEN** the message warns that commands run directly on the host
