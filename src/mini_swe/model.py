"""Model adapters: anything with `query(messages) -> str` can drive the agent."""

from __future__ import annotations

from typing import Any, Protocol


class Model(Protocol):
    def query(self, messages: list[dict[str, str]]) -> str: ...


class LitellmModel:
    """Any provider LiteLLM supports, e.g. "anthropic/claude-sonnet-5-5" or "openai/gpt-...".

    The provider's API key is read from the environment by LiteLLM.
    """

    def __init__(self, model_name: str, **kwargs: Any):
        self.model_name = model_name
        self.kwargs = kwargs

    def query(self, messages: list[dict[str, str]]) -> str:
        import litellm  # imported lazily: slow to import, and not needed in tests

        response = litellm.completion(model=self.model_name, messages=messages, **self.kwargs)
        return response.choices[0].message.content or ""
