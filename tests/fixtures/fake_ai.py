"""Stand-in for the Anthropic client in tests: records requests, answers with fixed text.

Give one text to answer every request with it, or a list to answer requests in order.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class FakeClient:
    def __init__(self, text: str | list[str], stop: str = "end_turn") -> None:
        self.requests: list[dict[str, Any]] = []
        self._texts = [text] if isinstance(text, str) else list(text)
        self._repeat = isinstance(text, str)
        self._stop = stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw: Any) -> Any:
        self.requests.append(kw)
        if not self._texts:
            raise AssertionError(f"FakeClient: no reply left for request {len(self.requests)}")
        text = self._texts[0] if self._repeat else self._texts.pop(0)
        block = SimpleNamespace(type="text", text=text)
        return SimpleNamespace(stop_reason=self._stop, content=[block], stop_details=None)
