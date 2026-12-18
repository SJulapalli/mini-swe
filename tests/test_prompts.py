from mini_swe import prompts
from mini_swe.agent import Agent, AgentConfig, parse_action
from mini_swe.environment import LocalEnvironment

from helpers import ScriptedModel


def render_all(tmp_path):
    agent = Agent(ScriptedModel([]), LocalEnvironment(cwd=str(tmp_path)), AgentConfig())
    cfg = agent.config
    return {
        "system": agent.render(cfg.system_template),
        "instance": agent.render(cfg.instance_template, task="Fix the failing test in test_utils.py"),
        "format_error": agent.render(cfg.format_error_template, error="boom"),
        "timeout": agent.render(cfg.timeout_template, output="partial"),
        "observation": agent.render(cfg.observation_template, returncode=0, output="hi"),
    }


def test_all_templates_render(tmp_path):
    rendered = render_all(tmp_path)
    assert all(rendered.values())


def test_example_reply_is_valid_and_in_prompt(tmp_path):
    assert parse_action(prompts.EXAMPLE_REPLY) == "ls -la"
    assert prompts.EXAMPLE_REPLY in render_all(tmp_path)["system"]


def test_system_prompt_content(tmp_path):
    system = render_all(tmp_path)["system"]
    assert "only tool" in system and "no other tools" in system.lower()
    assert "NEW bash subprocess" in system and "cd src &&" in system
    assert "killed after 60 seconds" in system
    assert f"echo {prompts.MARKER} && git diff" in system


def test_instance_prompt_contains_task_and_cwd(tmp_path):
    instance = render_all(tmp_path)["instance"]
    assert "Fix the failing test in test_utils.py" in instance
    assert str(tmp_path) in instance


class FakeSandbox:
    def __init__(self, network, credentials, background_survives=True):
        self.network, self.credentials = network, credentials
        self.background_survives = background_survives


def render_system(tmp_path, sandbox):
    env = LocalEnvironment(cwd=str(tmp_path), sandbox=sandbox)
    agent = Agent(ScriptedModel([]), env, AgentConfig())
    return agent.render(agent.config.system_template)


def test_no_sandbox_section_when_off(tmp_path):
    system = render_system(tmp_path, None)
    assert "## Sandbox" not in system and "TMPDIR" not in system and "background it" in system


def test_sandbox_section(tmp_path):
    system = render_system(tmp_path, FakeSandbox(network=True, credentials=False))
    assert "## Sandbox" in system and "$TMPDIR" in system
    assert "Network access is available" in system and "credentials are blocked" in system


def test_sandbox_section_follows_flags(tmp_path):
    sandbox = FakeSandbox(network=False, credentials=True, background_survives=False)
    system = render_system(tmp_path, sandbox)
    assert "no network access" in system and "credentials can be read" in system
    assert "background it" not in system and "Background processes are stopped" in system
