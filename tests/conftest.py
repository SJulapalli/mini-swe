import os

import pytest


@pytest.fixture(autouse=True)
def isolated_environ(tmp_path_factory):
    """Never read the developer's real ~/.config/mini-swe/.env, and undo os.environ changes.

    cli.main() writes env-file values into os.environ, which monkeypatch cannot track,
    so the whole environment is snapshotted and restored around every test.
    """
    saved = dict(os.environ)
    os.environ["XDG_CONFIG_HOME"] = str(tmp_path_factory.mktemp("xdg"))
    os.environ.pop("MINI_SWE_ENV_FILE", None)
    yield
    os.environ.clear()
    os.environ.update(saved)
