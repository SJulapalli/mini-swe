import base64
import json
import os
from pathlib import Path

import pytest

from mini_swe import cli

from mini_swe.sandbox import SandboxUnavailable

from helpers import SUBMIT, ScriptedModel, bash, sandbox_available

HAS_SANDBOX = sandbox_available()
needs_sandbox = pytest.mark.skipif(not HAS_SANDBOX, reason="no working sandbox here")


@pytest.fixture(autouse=True)
def run_without_sandbox_if_unavailable(monkeypatch):
    """Let the tests that are not about the sandbox run on machines that have none."""
    if not HAS_SANDBOX:
        monkeypatch.setattr(cli, "create_sandbox", lambda *args, **kwargs: None)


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


def test_env_file_secrets_redacted_without_sandbox(fake_model, tmp_path):
    path = write_default_env(f"MINI_SWE_MODEL=m\nANTHROPIC_API_KEY={SECRET}\n")
    fake_model["replies"] = [bash(f"cat {path}"), bash("echo ${ANTHROPIC_API_KEY:-unset}"), SUBMIT]
    out = tmp_path / "run.json"
    assert cli.main(["--no-sandbox", "--cwd", str(tmp_path), "--output", str(out), "t"]) == 0
    saved = out.read_text()
    assert SECRET not in saved
    messages = json.loads(saved)["messages"]
    assert "ANTHROPIC_API_KEY=[REDACTED]" in messages[3]["content"]
    assert "unset" in messages[5]["content"]


# --- sandbox --------------------------------------------------------------------------


@needs_sandbox
def test_env_file_unreadable_in_sandbox(fake_model, tmp_path):
    path = write_default_env(f"MINI_SWE_MODEL=m\nANTHROPIC_API_KEY={SECRET}\n")
    fake_model["replies"] = [bash(f"cat {path}; base64 < {path}"), SUBMIT]
    out = tmp_path / "run.json"
    assert cli.main(["--cwd", str(tmp_path), "--output", str(out), "t"]) == 0
    assert fake_model["api_key"] == SECRET  # mini-swe itself still loaded it
    observation = json.loads(out.read_text())["messages"][3]["content"]
    encoded = base64.b64encode(path.read_bytes()).decode()
    assert "ANTHROPIC_API_KEY" not in observation and encoded[:20] not in observation


@needs_sandbox
def test_sandboxed_by_default(fake_model, tmp_path, capsys):
    outside, work = tmp_path / "outside", tmp_path / "work"
    work.mkdir()
    fake_model["replies"] = [bash(f"touch {outside}; touch inside"), SUBMIT]
    assert cli.main(["--model", "m", "--cwd", str(work), "t"]) == 0
    assert (work / "inside").exists() and not outside.exists()
    err = capsys.readouterr().err
    assert f"Sandbox: on. Writable: {work.resolve()}. Network: allowed. Credentials: blocked." in err


def test_no_sandbox_flag(fake_model, tmp_path, capsys):
    outside, work = tmp_path / "outside", tmp_path / "work"
    work.mkdir()
    fake_model["replies"] = [bash(f"touch {outside}"), SUBMIT]
    # --read-credentials is redundant here, not an error
    argv = ["--no-sandbox", "--read-credentials", "--model", "m", "--cwd", str(work), "t"]
    assert cli.main(argv) == 0
    assert outside.exists()
    assert "Sandbox: OFF" in capsys.readouterr().err


@needs_sandbox
def test_network_and_credential_flags(fake_model, tmp_path, capsys):
    argv = ["--no-network", "--read-credentials", "--model", "m", "--cwd", str(tmp_path), "t"]
    assert cli.main(argv) == 0
    assert "Network: blocked. Credentials: READABLE." in capsys.readouterr().err


def test_no_network_needs_the_sandbox(fake_model, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--no-sandbox", "--no-network", "--model", "m", "t"])
    assert exc.value.code != 0 and "--no-network" in capsys.readouterr().err
    assert fake_model["name"] is None


def test_unavailable_sandbox_stops_before_the_model(fake_model, monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise SandboxUnavailable("`bwrap` was not found")

    monkeypatch.setattr(cli, "create_sandbox", unavailable)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--model", "m", "t"])
    err = capsys.readouterr().err
    assert exc.value.code != 0 and "bwrap" in err and "--no-sandbox" in err
    assert fake_model["name"] is None


@needs_sandbox
@pytest.mark.parametrize("error", [None, KeyboardInterrupt, RuntimeError])
def test_temp_folder_always_removed(monkeypatch, tmp_path, error):
    created = []
    real = cli.create_sandbox
    monkeypatch.setattr(cli, "create_sandbox", lambda *a, **k: created.append(real(*a, **k)) or created[-1])

    class Model:
        def query(self, messages):
            assert Path(created[0].tmp).exists()
            if error:
                raise error
            return SUBMIT

    monkeypatch.setattr(cli, "LitellmModel", lambda name: Model())
    try:
        cli.main(["--model", "m", "--cwd", str(tmp_path), "t"])
    except RuntimeError:
        pass
    assert not Path(created[0].tmp).exists()


def test_output_never_written_through_a_planted_link(fake_model, tmp_path, capsys):
    target, work = tmp_path / "zshrc", tmp_path / "work"
    work.mkdir()
    target.write_text("original")
    fake_model["replies"] = [bash(f"ln -s {target} run.json"), SUBMIT]
    cli.main(["--model", "m", "--cwd", str(work), "--output", str(work / "run.json"), "t"])
    assert target.read_text() == "original"
    assert "Could not save" in capsys.readouterr().err
