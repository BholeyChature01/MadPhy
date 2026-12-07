"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from madphy.core import plugin as plugin_mod
from tests.fixtures.toy_plugin import PLUGIN


@pytest.fixture
def toy_registered(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Registry containing only the toy plugin (entry points and env ignored)."""
    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    plugin_mod.clear_plugins()
    monkeypatch.setattr(plugin_mod, "_discovered", True)
    plugin_mod.register_plugin(PLUGIN)
    yield
    plugin_mod.clear_plugins()
