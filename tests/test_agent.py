from mini_swe.agent import Agent, AgentConfig
from mini_swe.environment import LocalEnvironment

from helpers import MARKER, SUBMIT, ScriptedModel, bash


def make_agent(tmp_path, replies, timeout=10, **config):
    model = ScriptedModel(replies)
    env = LocalEnvironment(cwd=str(tmp_path), timeout=timeout)
    return Agent(model, env, AgentConfig(timeout=timeout, **config)), model


def test_history_starts_with_system_and_task(tmp_path):
    agent, model = make_agent(tmp_path, [SUBMIT])
    agent.run("do the thing")
    first = model.calls[0]
    assert [m["role"] for m in first] == ["system", "user"]
    assert "do the thing" in first[1]["content"]


def test_step_appends_reply_and_observation(tmp_path):
    agent, model = make_agent(tmp_path, [bash("echo hello"), SUBMIT])
    status, result, messages = agent.run("t")
    assert (status, result.strip()) == ("Submitted", "done")
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user", "assistant"]
    assert messages[2]["content"] == bash("echo hello")
    assert "<returncode>0</returncode>" in messages[3]["content"]
    assert "hello" in messages[3]["content"]
    # the model saw the observation on the next query
    assert model.calls[1] == messages[:4]


def test_failing_command_continues(tmp_path):
    agent, _ = make_agent(tmp_path, [bash("echo oops >&2; exit 3"), SUBMIT])
    status, _, messages = agent.run("t")
    assert status == "Submitted"
    assert "<returncode>3</returncode>" in messages[3]["content"] and "oops" in messages[3]["content"]


def test_format_error_runs_nothing(tmp_path):
    two_blocks = "```bash\ntouch a\n```\n```bash\ntouch b\n```"
    agent, _ = make_agent(tmp_path, [two_blocks, SUBMIT])
    status, _, messages = agent.run("t")
    assert status == "Submitted"
    assert not (tmp_path / "a").exists() and not (tmp_path / "b").exists()
    assert messages[2] == {"role": "assistant", "content": two_blocks}
    assert messages[3]["role"] == "user" and "2 were found" in messages[3]["content"]


def test_timeout_is_reported(tmp_path):
    agent, _ = make_agent(tmp_path, [bash("echo partial; sleep 100"), SUBMIT], timeout=1)
    status, _, messages = agent.run("t")
    assert status == "Submitted"
    assert "timed out after 1 seconds" in messages[3]["content"]
    assert "partial" in messages[3]["content"]


def test_step_limit(tmp_path):
    agent, model = make_agent(tmp_path, [bash("echo 1")] * 3 + [SUBMIT], step_limit=3)
    status, _, _ = agent.run("t")
    assert status == "LimitsExceeded"
    assert len(model.calls) == 3


def test_format_errors_count_toward_limit(tmp_path):
    agent, model = make_agent(tmp_path, ["nope", "nope", SUBMIT], step_limit=2)
    assert agent.run("t").exit_status == "LimitsExceeded"
    assert len(model.calls) == 2


def test_zero_step_limit_is_unlimited(tmp_path):
    agent, model = make_agent(tmp_path, ["nope"] * 60 + [SUBMIT], step_limit=0)
    assert agent.run("t").exit_status == "Submitted"
    assert len(model.calls) == 61


def test_submit_stops_without_another_query(tmp_path):
    agent, model = make_agent(tmp_path, [bash(f"echo {MARKER} && printf 'line1\\nline2'")])
    status, result, _ = agent.run("t")
    assert (status, result) == ("Submitted", "line1\nline2")
    assert len(model.calls) == 1


def test_leading_whitespace_before_marker(tmp_path):
    agent, _ = make_agent(tmp_path, [bash(f"echo; echo {MARKER}")])
    assert agent.run("t").exit_status == "Submitted"


def test_marker_on_later_line_does_not_submit(tmp_path):
    agent, model = make_agent(tmp_path, [bash(f"echo hi && echo {MARKER}"), SUBMIT])
    status, _, messages = agent.run("t")
    assert status == "Submitted" and len(model.calls) == 2
    assert MARKER in messages[3]["content"]


def test_observation_is_truncated(tmp_path):
    agent, _ = make_agent(tmp_path, [bash("seq 1 5000"), SUBMIT], output_limit=200)
    messages = agent.run("t").messages
    assert "characters elided" in messages[3]["content"]
    assert len(messages[3]["content"]) < 500


def test_marker_detected_before_truncation(tmp_path):
    agent, _ = make_agent(tmp_path, [bash(f"echo {MARKER} && seq 1 5000")], output_limit=200)
    status, result, _ = agent.run("t")
    assert status == "Submitted"
    assert result.split() == [str(i) for i in range(1, 5001)]


def test_custom_system_template(tmp_path):
    agent, _ = make_agent(tmp_path, [SUBMIT], system_template="Custom agent in {cwd}")
    assert agent.run("t").messages[0] == {"role": "system", "content": f"Custom agent in {tmp_path}"}


def test_on_message_sees_every_message(tmp_path):
    seen = []
    agent, _ = make_agent(tmp_path, [bash("echo hi"), SUBMIT])
    agent.on_message = seen.append
    messages = agent.run("t").messages
    assert seen == messages
