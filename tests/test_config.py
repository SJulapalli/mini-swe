import pytest

from mini_swe.config import find_env_file, load_env_file, resolve_settings


def make_file(path, text="A=1\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


# --- location -------------------------------------------------------------------------


def test_flag_wins_and_is_explicit(tmp_path):
    environ = {"MINI_SWE_ENV_FILE": "/other.env", "XDG_CONFIG_HOME": str(tmp_path)}
    path, explicit = find_env_file(str(tmp_path / "my.env"), environ)
    assert (path, explicit) == (tmp_path / "my.env", True)


def test_env_var_location_is_explicit_even_if_missing(tmp_path):
    path, explicit = find_env_file(None, {"MINI_SWE_ENV_FILE": str(tmp_path / "missing.env")})
    assert (path, explicit) == (tmp_path / "missing.env", True)


def test_xdg_config_home(tmp_path):
    expected = make_file(tmp_path / "cfg" / "mini-swe" / ".env")
    assert find_env_file(None, {"XDG_CONFIG_HOME": str(tmp_path / "cfg")}) == (expected, False)


def test_home_fallback(tmp_path):
    expected = make_file(tmp_path / ".config" / "mini-swe" / ".env")
    assert find_env_file(None, {"HOME": str(tmp_path)}) == (expected, False)


def test_missing_default_is_none(tmp_path):
    assert find_env_file(None, {"XDG_CONFIG_HOME": str(tmp_path)}) == (None, False)


def test_current_directory_env_is_ignored(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    make_file(repo / ".env", "MINI_SWE_MODEL=repo-model\n")
    monkeypatch.chdir(repo)
    assert find_env_file(None, {"HOME": str(tmp_path / "home")}) == (None, False)


# --- parsing --------------------------------------------------------------------------


def test_load_parses_dotenv_syntax(tmp_path):
    path = make_file(
        tmp_path / ".env",
        "# comment\n"
        "export A=1\n"
        'B="quoted value"\n'
        "C='single # not a comment'\n"
        "D=\n"
        "NO_VALUE\n",
    )
    assert load_env_file(path) == {"A": "1", "B": "quoted value", "C": "single # not a comment", "D": ""}


# --- settings -------------------------------------------------------------------------


def test_defaults():
    s = resolve_settings(None, None, None, {})
    assert (s.model, s.step_limit, s.timeout) == (None, 50, 60)


def test_environ_beats_default():
    environ = {"MINI_SWE_MODEL": "m1", "MINI_SWE_STEP_LIMIT": "7", "MINI_SWE_TIMEOUT": "15"}
    s = resolve_settings(None, None, None, environ)
    assert (s.model, s.step_limit, s.timeout) == ("m1", 7, 15.0)


def test_flag_beats_environ():
    environ = {"MINI_SWE_MODEL": "m1", "MINI_SWE_STEP_LIMIT": "7", "MINI_SWE_TIMEOUT": "15"}
    s = resolve_settings("m2", 3, 2.5, environ)
    assert (s.model, s.step_limit, s.timeout) == ("m2", 3, 2.5)


def test_zero_flag_is_not_treated_as_missing():
    assert resolve_settings(None, 0, None, {"MINI_SWE_STEP_LIMIT": "7"}).step_limit == 0


@pytest.mark.parametrize("var", ["MINI_SWE_STEP_LIMIT", "MINI_SWE_TIMEOUT"])
def test_malformed_number_names_variable(var):
    with pytest.raises(ValueError, match=var):
        resolve_settings(None, None, None, {var: "lots"})
