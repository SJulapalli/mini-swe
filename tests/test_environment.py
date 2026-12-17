import os
import time

import pytest

from mini_swe.environment import ExecutionTimeoutError, LocalEnvironment, truncate_output


@pytest.fixture
def env(tmp_path):
    return LocalEnvironment(cwd=str(tmp_path), timeout=10)


def run(env, command):
    return env.execute(command)["output"].strip()


def test_cd_does_not_persist(env, tmp_path):
    env.execute("cd /")
    assert os.path.realpath(run(env, "pwd")) == os.path.realpath(tmp_path)


def test_export_does_not_persist(env):
    env.execute("export MINI_SWE_TEST_VAR=1")
    assert run(env, "echo ${MINI_SWE_TEST_VAR:-unset}") == "unset"


def test_runs_under_bash(env):
    assert run(env, "[[ -n $BASH_VERSION ]] && echo yes") == "yes"


def test_stderr_merged_with_returncode(env):
    result = env.execute("echo out; echo error >&2; exit 2")
    assert result["returncode"] == 2
    assert result["output"].split() == ["out", "error"]


def test_timeout_returns_quickly_with_partial_output(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), timeout=1)
    start = time.monotonic()
    with pytest.raises(ExecutionTimeoutError) as exc:
        env.execute("echo partial; sleep 1000")
    assert time.monotonic() - start < 5
    assert "partial" in exc.value.output


def test_timeout_kills_background_children(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), timeout=1)
    with pytest.raises(ExecutionTimeoutError):
        env.execute("sleep 300 & echo $! > child.pid; wait")
    pid = int((tmp_path / "child.pid").read_text())
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail(f"background child {pid} survived the timeout")


def test_stdin_is_closed(env):
    assert run(env, "read x; echo got:$x") == "got:"


def test_pager_disabled(env):
    assert run(env, "echo $PAGER $MANPAGER") == "cat cat"
    out = run(
        env,
        "git init -q && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m init && git log --oneline",
    )
    assert out.endswith("init")


def test_truncates_large_output():
    text = "a" * 25_000 + "b" * 25_000
    out = truncate_output(text, 10_000)
    assert out.startswith("a" * 5_000) and out.endswith("b" * 5_000)
    assert "40000 characters elided" in out
    assert len(out) < 10_500


def test_small_output_unchanged():
    assert truncate_output("hello", 10_000) == "hello"


# --- env-file isolation ---------------------------------------------------------------

SECRET = "sk-ant-secret123"


def test_hidden_key_removed_even_if_in_shell(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    env = LocalEnvironment(cwd=str(tmp_path), hidden_env={"ANTHROPIC_API_KEY": SECRET})
    assert run(env, "echo ${ANTHROPIC_API_KEY:-unset}") == "unset"


def test_other_variables_still_inherited(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), hidden_env={"ANTHROPIC_API_KEY": SECRET})
    assert run(env, "echo $HOME") == os.environ["HOME"]


def test_secret_redacted_from_output(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), hidden_env={"ANTHROPIC_API_KEY": SECRET})
    (tmp_path / "leak.env").write_text(f"ANTHROPIC_API_KEY={SECRET}\n")
    assert run(env, "cat leak.env") == "ANTHROPIC_API_KEY=[REDACTED]"


def test_settings_and_short_values_not_redacted(tmp_path):
    hidden = {"MINI_SWE_MODEL": "anthropic/claude-sonnet-5-5", "FLAG": "true"}
    env = LocalEnvironment(cwd=str(tmp_path), hidden_env=hidden)
    assert run(env, "echo anthropic/claude-sonnet-5-5 true") == "anthropic/claude-sonnet-5-5 true"


def test_longest_secret_replaced_first(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), hidden_env={"A": "secret-abc", "B": "secret-abcdef"})
    assert run(env, "echo secret-abcdef") == "[REDACTED]"


def test_timeout_output_redacted(tmp_path):
    env = LocalEnvironment(cwd=str(tmp_path), timeout=1, hidden_env={"ANTHROPIC_API_KEY": SECRET})
    with pytest.raises(ExecutionTimeoutError) as exc:
        env.execute(f"echo {SECRET}; sleep 100")
    assert SECRET not in exc.value.output and "[REDACTED]" in exc.value.output
