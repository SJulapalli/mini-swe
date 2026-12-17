import re

import pytest

from mini_swe.agent import FormatError, parse_action


def test_valid_reply():
    assert parse_action("THOUGHT: list files\n\n```bash\nls -la\n```\n") == "ls -la"


def test_multiline_heredoc_is_one_command():
    reply = "THOUGHT: write it\n\n```bash\ncat <<'EOF' > a.txt\nline1\nline2\nEOF\n```"
    assert parse_action(reply) == "cat <<'EOF' > a.txt\nline1\nline2\nEOF"


def test_chained_command_is_one_action():
    assert parse_action("THOUGHT: run\n\n```bash\ncd repo && pytest -x\n```") == "cd repo && pytest -x"


@pytest.mark.parametrize(
    "reply, message",
    [
        ("I think the task is done.", "none was found"),
        ("```bash\nls\n```\nthen\n```bash\npwd\n```", "2 were found"),
        ("```bash\nls\n```\n```python\nprint(1)\n```", "2 were found"),
        ("```python\nprint(1)\n```", "must be a `bash` block"),
        ("```\nls\n```", "must be a `bash` block"),
        ("```sh\nls\n```", "must be a `bash` block"),
        ("```bash\n   \n```", "command is empty"),
    ],
    ids=["prose-only", "two-bash", "bash-and-python", "python", "untagged", "sh", "empty"],
)
def test_rejects_invalid_replies(reply, message):
    with pytest.raises(FormatError, match=re.escape(message)):
        parse_action(reply)
