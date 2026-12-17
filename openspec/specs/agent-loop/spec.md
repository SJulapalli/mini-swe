# agent-loop Specification

## Purpose
Run the agent's step loop: query the model, run one command per step, append to a linear message history, enforce the step limit, and detect task completion through the output marker.

## Requirements

### Requirement: Linear conversation history
The agent SHALL keep a single ordered list of messages, each with a `role` (`system`, `user`, or `assistant`) and `content`. The list SHALL be sent to the model unchanged on every step. Every model reply and every observation SHALL be appended to the end of the list, and no earlier message SHALL be changed or removed.

#### Scenario: History starts with system and task messages
- **WHEN** the agent starts a run for a task
- **THEN** the history contains exactly two messages: the rendered system prompt (role `system`) followed by the rendered task prompt (role `user`)

#### Scenario: Reply and observation are appended
- **WHEN** the model returns a valid reply and the command runs
- **THEN** the reply is appended as an `assistant` message, followed by a `user` message containing the formatted observation

### Requirement: One action per step
Each step SHALL query the model once, extract exactly one bash command from the reply, run that one command, and append the result before the next step starts.

#### Scenario: Step runs exactly one command
- **WHEN** a step receives a valid reply containing one bash block
- **THEN** exactly one command is sent to the execution environment during that step

#### Scenario: Invalid reply runs nothing
- **WHEN** a step receives a reply that fails action validation
- **THEN** no command is run, the reply is appended as an `assistant` message, the format error message is appended as a `user` message, and the loop continues to the next step

### Requirement: Observation formatting
After a command runs, the agent SHALL append a `user` message containing the command's return code and its output.

#### Scenario: Successful command observation
- **WHEN** a command exits with return code 0 and prints `hello`
- **THEN** the appended observation includes the return code `0` and the output `hello`

#### Scenario: Failing command observation
- **WHEN** a command exits with a non-zero return code
- **THEN** the observation includes that return code and the combined stdout/stderr, and the loop continues

#### Scenario: Timed-out command observation
- **WHEN** a command exceeds the execution timeout
- **THEN** the appended observation tells the model that the command timed out and was killed, includes any partial output captured, and the loop continues

### Requirement: Step limit
The agent SHALL accept a configurable maximum number of steps (default 50). A step is one model query, whether or not its reply was valid. If the limit is reached before the task is complete, the run SHALL stop with exit status `LimitsExceeded`.

#### Scenario: Limit reached
- **WHEN** the step limit is 3 and the model has not signaled completion after 3 steps
- **THEN** the model is not queried a fourth time and the run returns exit status `LimitsExceeded`

#### Scenario: Format errors count toward the limit
- **WHEN** the step limit is 2 and both model replies are invalid
- **THEN** the run returns exit status `LimitsExceeded` after 2 model queries

#### Scenario: Unlimited steps
- **WHEN** the step limit is set to 0
- **THEN** no step limit is enforced

### Requirement: Task completion marker
The agent SHALL finish a task when a command's output, with leading whitespace removed, has `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` as its first line. The run SHALL then stop with exit status `Submitted`, and its result SHALL be the rest of the output after that first line.

#### Scenario: Agent submits
- **WHEN** the model runs `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git diff`
- **THEN** the run stops without another model query, the exit status is `Submitted`, and the result is the `git diff` output

#### Scenario: Marker not on the first line
- **WHEN** a command's output contains `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` on a line other than the first
- **THEN** the run does not finish, and the output is appended as a normal observation

### Requirement: Run result
A finished run SHALL return an exit status (`Submitted` or `LimitsExceeded`), a result string, and the full message history.

#### Scenario: Result returned to caller
- **WHEN** a run ends for any reason
- **THEN** the caller receives the exit status, the result string, and the complete history
