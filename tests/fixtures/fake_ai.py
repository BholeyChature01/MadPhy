"""Stand-in for the Anthropic client in tests: records requests, answers with fixed text."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class FakeClient:
    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.requests: list[dict[str, Any]] = []
        block = SimpleNamespace(type="text", text=text)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._reply = SimpleNamespace(stop_reason=stop, content=[block], stop_details=None)

    def _create(self, **kw: Any) -> Any:
        self.requests.append(kw)
        return self._reply
