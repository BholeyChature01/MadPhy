"""Tests for madphy.core.plugin."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, ClassVar

import pytest

from madphy.core import plugin as plugin_mod
from madphy.core.errors import PluginError
from madphy.core.plugin import (
    DomainPlugin,
    discover_plugins,
    get_plugin,
    register_plugin,
    spec_models,
    validate_plugin,
)
from madphy.core.spec import SpecBase
from tests.fixtures.toy_plugin import PLUGIN, ToyPlugin, ToySpec


@pytest.fixture
def empty_registry(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv(plugin_mod.EXTRA_PLUGINS_ENV, raising=False)
    monkeypatch.setattr(plugin_mod, "entry_points", lambda group: [])
    plugin_mod.clear_plugins()
    yield
    plugin_mod.clear_plugins()


def test_toy_plugin_satisfies_protocol() -> None:
    assert isinstance(PLUGIN, DomainPlugin)
    assert validate_plugin(PLUGIN) is PLUGIN


def test_validate_rejects_non_plugins_and_classes() -> None:
    with pytest.raises(PluginError):
        validate_plugin(object())
    with pytest.raises(PluginError):
        validate_plugin(ToyPlugin)


def test_validate_rejects_domain_mismatch() -> None:
    class Other(SpecBase):
        DOMAIN: ClassVar[str] = "other"
        SCHEMA_VERSION: ClassVar[str] = "1"

    class Bad(ToyPlugin):
        spec_model: type[SpecBase] = Other

    with pytest.raises(PluginError, match="DOMAIN"):
        validate_plugin(Bad())


def test_register_get_and_duplicate(empty_registry: None) -> None:
    register_plugin(PLUGIN)
    assert get_plugin("toy") is PLUGIN
    assert spec_models() == {"toy": ToySpec}
    with pytest.raises(PluginError, match="already registered"):
        register_plugin(ToyPlugin())
    register_plugin(ToyPlugin(), replace=True)


def test_unknown_plugin_lists_known(empty_registry: None) -> None:
    register_plugin(PLUGIN)
    with pytest.raises(PluginError, match=r"'rocket'.*toy"):
        get_plugin("rocket")


def test_discover_from_entry_points(monkeypatch: pytest.MonkeyPatch, empty_registry: None) -> None:
    class FakeEP:
        name = "toy"

        def load(self) -> Callable[[], ToyPlugin]:
            return ToyPlugin  # a factory

    monkeypatch.setattr(plugin_mod, "entry_points", lambda group: [FakeEP()])
    discover_plugins()
    assert isinstance(get_plugin("toy"), ToyPlugin)


def test_broken_entry_point_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, empty_registry: None
) -> None:
    class BrokenEP:
        name = "broken"

        def load(self) -> object:
            raise ImportError("missing dependency")

    monkeypatch.setattr(plugin_mod, "entry_points", lambda group: [BrokenEP()])
    with pytest.raises(PluginError, match="broken"):
        discover_plugins()


def test_discover_from_env(monkeypatch: pytest.MonkeyPatch, empty_registry: None) -> None:
    monkeypatch.setenv(plugin_mod.EXTRA_PLUGINS_ENV, "tests.fixtures.toy_plugin:PLUGIN")
    assert get_plugin("toy") is PLUGIN


def test_bad_env_reference(monkeypatch: pytest.MonkeyPatch, empty_registry: None) -> None:
    monkeypatch.setenv(plugin_mod.EXTRA_PLUGINS_ENV, "no_such_module_xyz:PLUGIN")
    with pytest.raises(PluginError, match="cannot load"):
        discover_plugins()


def test_models_listing_has_fidelity_and_citation() -> None:
    (info,) = PLUGIN.models()
    assert info.fidelity.value == "L0"
    assert info.source.citations
