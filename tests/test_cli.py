import json
import os
from pathlib import Path

import pytest

from mini_swe import cli

from helpers import SUBMIT, ScriptedModel, bash


@pytest.fixture
def fake_model(monkeypatch):
    """Patch the CLI's model class; records the model name and the API key it would see."""
    state = {"replies": [SUBMIT], "name": None, "api_key": None}

    def factory(name):
        state["name"] = name
        state["api_key"] = os.environ.get("ANTHROPIC_API_KEY")  # what LiteLLM would read
        return ScriptedModel(state["replies"])

    monkeypatch.setattr(cli, "LitellmModel", factory)
    return state


def test_missing_task_exits_nonzero(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code != 0
    assert "usage" in capsys.readouterr().err


def test_missing_model_is_an_error(monkeypatch, capsys):
    monkeypatch.delenv("MINI_SWE_MODEL", raising=False)
    with pytest.raises(SystemExit) as exc:
        cli.main(["a task"])
    assert exc.value.code != 0
    assert "MINI_SWE_MODEL" in capsys.readouterr().err


def test_model_from_environment(monkeypatch, fake_model, tmp_path):
    monkeypatch.setenv("MINI_SWE_MODEL", "env-model")
    assert cli.main(["--cwd", str(tmp_path), "a task"]) == 0
    assert fake_model["name"] == "env-model"


def test_output_written_and_progress_printed(fake_model, tmp_path, capsys):
    fake_model["replies"] = [bash("echo hello"), SUBMIT]
    out = tmp_path / "run.json"
    code = cli.main(["--model", "m", "--cwd", str(tmp_path), "--output", str(out), "a task"])
    assert code == 0
    data = json.loads(out.read_text())
    assert set(data) == {"exit_status", "result", "messages"}
    assert data["exit_status"] == "Submitted" and data["result"].strip() == "done"
    printed = capsys.readouterr().out
    assert "hello" in printed and "Exit status: Submitted" in printed


def test_step_limit_option(fake_model, tmp_path):
    fake_model["replies"] = [bash("echo 1"), SUBMIT]
    out = tmp_path / "run.json"
    code = cli.main(["--model", "m", "--cwd", str(tmp_path), "--step-limit", "1", "--output", str(out), "t"])
    assert code == 1
    assert json.loads(out.read_text())["exit_status"] == "LimitsExceeded"


def test_interrupt_saves_history(monkeypatch, tmp_path):
    class Interrupting:
        def query(self, messages):
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "LitellmModel", lambda name: Interrupting())
    out = tmp_path / "run.json"
    code = cli.main(["--model", "m", "--cwd", str(tmp_path), "--output", str(out), "t"])
    assert code == 130
    data = json.loads(out.read_text())
    assert data["exit_status"] == "Interrupted"
    assert [m["role"] for m in data["messages"]] == ["system", "user"]


# --- env file -------------------------------------------------------------------------

SECRET = "sk-ant-secret123"


def write_default_env(text: str) -> Path:
    """Write the per-user env file at the (test-isolated) XDG location."""
    path = Path(os.environ["XDG_CONFIG_HOME"]) / "mini-swe" / ".env"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_settings_from_default_env_file(fake_model, tmp_path):
    write_default_env("MINI_SWE_MODEL=m1\nMINI_SWE_STEP_LIMIT=1\nMINI_SWE_TIMEOUT=15\n")
    fake_model["replies"] = [bash("echo 1"), SUBMIT]
    out = tmp_path / "run.json"
    assert cli.main(["--cwd", str(tmp_path), "--output", str(out), "t"]) == 1
    data = json.loads(out.read_text())
    assert fake_model["name"] == "m1"
    assert data["exit_status"] == "LimitsExceeded"  # step limit 1 came from the file
    assert "killed after 15 seconds" in data["messages"][0]["content"]


def test_flag_overrides_env_file(fake_model, tmp_path):
    write_default_env("MINI_SWE_MODEL=m1\nMINI_SWE_STEP_LIMIT=1\n")
    fake_model["replies"] = [bash("echo 1"), SUBMIT]
    assert cli.main(["--cwd", str(tmp_path), "--step-limit", "3", "--model", "m2", "t"]) == 0
    assert fake_model["name"] == "m2"


def test_env_file_overrides_stale_shell_key(fake_model, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "old-shell-key")
    write_default_env(f"ANTHROPIC_API_KEY={SECRET}\nMINI_SWE_MODEL=m\n")
    assert cli.main(["--cwd", str(tmp_path), "t"]) == 0
    assert fake_model["api_key"] == SECRET


def test_explicit_env_file_flag(fake_model, tmp_path):
    custom = tmp_path / "my.env"
    custom.write_text("MINI_SWE_MODEL=from-flag-file\n")
    write_default_env("MINI_SWE_MODEL=from-default-file\n")
    assert cli.main(["--cwd", str(tmp_path), "--env-file", str(custom), "t"]) == 0
    assert fake_model["name"] == "from-flag-file"


@pytest.mark.parametrize("via", ["flag", "env var"])
def test_missing_explicit_env_file_errors_before_model(fake_model, monkeypatch, capsys, tmp_path, via):
    missing = str(tmp_path / "nope" / ".env")
    argv = ["--model", "m", "t"]
    if via == "flag":
        argv = ["--env-file", missing, *argv]
    else:
        monkeypatch.setenv("MINI_SWE_ENV_FILE", missing)
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code != 0
    assert missing in capsys.readouterr().err
    assert fake_model["name"] is None


def test_malformed_number_in_env_file(fake_model, capsys):
    write_default_env("MINI_SWE_MODEL=m\nMINI_SWE_STEP_LIMIT=lots\n")
    with pytest.raises(SystemExit) as exc:
        cli.main(["t"])
    assert exc.value.code != 0
    assert "MINI_SWE_STEP_LIMIT" in capsys.readouterr().err


def test_target_repo_env_is_not_loaded(fake_model, monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("MINI_SWE_MODEL", raising=False)
    (tmp_path / ".env").write_text("MINI_SWE_MODEL=repo-model\n")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cli.main(["--cwd", str(tmp_path), "t"])
    assert "no model given" in capsys.readouterr().err


def test_load_message_names_without_values(fake_model, capsys, tmp_path):
    path = write_default_env(f"MINI_SWE_MODEL=m\nANTHROPIC_API_KEY={SECRET}\n")
    cli.main(["--cwd", str(tmp_path), "t"])
    captured = capsys.readouterr()
    assert f"Loaded env file {path}: ANTHROPIC_API_KEY, MINI_SWE_MODEL" in captured.err
    assert SECRET not in captured.err + captured.out


def test_agent_cannot_leak_env_file_secrets(fake_model, tmp_path):
    path = write_default_env(f"MINI_SWE_MODEL=m\nANTHROPIC_API_KEY={SECRET}\n")
    fake_model["replies"] = [bash(f"cat {path}"), bash("echo ${ANTHROPIC_API_KEY:-unset}"), SUBMIT]
    out = tmp_path / "run.json"
    assert cli.main(["--cwd", str(tmp_path), "--output", str(out), "t"]) == 0
    saved = out.read_text()
    assert SECRET not in saved
    messages = json.loads(saved)["messages"]
    assert "ANTHROPIC_API_KEY=[REDACTED]" in messages[3]["content"]
    assert "unset" in messages[5]["content"]
