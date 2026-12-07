"""Domain plugin interface and registry (CLAUDE.md §5, "Plugin interface (keep it small)").

A plugin provides a spec schema, ``design()``, its physics models with declared fidelity,
its verification checks, an optional geometry builder (Phase 3) and its export targets.

Plugins are found in two ways:

* installed packages that declare an entry point in the ``madphy.plugins`` group, whose
  object is a plugin instance or a zero-argument factory returning one;
* the ``MADPHY_EXTRA_PLUGINS`` environment variable, a comma-separated list of
  ``module:attribute`` references. This is meant for development and tests.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable, Sequence
from importlib.metadata import entry_points
from typing import Any, Protocol, runtime_checkable

from madphy.core.design import Design
from madphy.core.errors import PluginError
from madphy.core.provenance import ModelInfo
from madphy.core.spec import SpecBase
from madphy.core.verification import CheckRegistry

__all__ = [
    "ENTRY_POINT_GROUP",
    "EXTRA_PLUGINS_ENV",
    "DomainPlugin",
    "clear_plugins",
    "discover_plugins",
    "get_plugin",
    "plugins",
    "register_plugin",
    "spec_models",
    "validate_plugin",
]

ENTRY_POINT_GROUP = "madphy.plugins"
EXTRA_PLUGINS_ENV = "MADPHY_EXTRA_PLUGINS"


@runtime_checkable
class DomainPlugin(Protocol):
    name: str
    spec_model: type[SpecBase]
    # Design -> list[madphy.geometry.parts.RevolvedPart], or None if the domain has no solids
    geometry_builder: Callable[..., Any] | None
    export_targets: Sequence[str]

    def design(self, spec: SpecBase) -> Design: ...

    def models(self) -> Sequence[ModelInfo]: ...

    def checks(self) -> CheckRegistry: ...


_REGISTRY: dict[str, DomainPlugin] = {}
_discovered = False


def validate_plugin(obj: object) -> DomainPlugin:
    """Return ``obj`` if it satisfies the plugin interface, else raise PluginError."""
    if isinstance(obj, type) or not isinstance(obj, DomainPlugin):
        raise PluginError(f"{obj!r} does not implement the DomainPlugin interface")
    if not obj.name or not isinstance(obj.name, str):
        raise PluginError(f"plugin {obj!r} has no name")
    if not (isinstance(obj.spec_model, type) and issubclass(obj.spec_model, SpecBase)):
        raise PluginError(f"plugin {obj.name!r}: spec_model must subclass SpecBase")
    if obj.name != obj.spec_model.DOMAIN:
        raise PluginError(
            f"plugin {obj.name!r}: spec_model.DOMAIN is {obj.spec_model.DOMAIN!r}, "
            "it must equal the plugin name"
        )
    return obj


def register_plugin(plugin: object, *, replace: bool = False) -> DomainPlugin:
    p = validate_plugin(plugin)
    if p.name in _REGISTRY and not replace and _REGISTRY[p.name] is not p:
        raise PluginError(f"plugin {p.name!r} is already registered")
    _REGISTRY[p.name] = p
    return p


def clear_plugins() -> None:
    """Forget all registered plugins (tests only)."""
    global _discovered
    _REGISTRY.clear()
    _discovered = False


def _instantiate(obj: object, origin: str) -> object:
    if isinstance(obj, type) or (callable(obj) and not isinstance(obj, DomainPlugin)):
        return obj()  # a class or factory function
    if isinstance(obj, DomainPlugin):
        return obj
    raise PluginError(f"{origin}: {obj!r} is neither a plugin nor a plugin factory")


def _load_reference(ref: str) -> object:
    module_name, _, attr = ref.strip().partition(":")
    if not module_name or not attr:
        raise PluginError(f"bad plugin reference {ref!r}; expected 'module:attribute'")
    try:
        module = importlib.import_module(module_name)
        return getattr(module, attr)
    except (ImportError, AttributeError) as exc:
        raise PluginError(f"cannot load plugin {ref!r}: {exc}") from exc


def discover_plugins() -> None:
    """Load plugins from entry points and ``MADPHY_EXTRA_PLUGINS`` (once per process)."""
    global _discovered
    if _discovered:
        return
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            obj = ep.load()
        except Exception as exc:
            raise PluginError(f"entry point {ep.name!r} failed to load: {exc}") from exc
        register_plugin(_instantiate(obj, f"entry point {ep.name!r}"))
    for ref in filter(None, os.environ.get(EXTRA_PLUGINS_ENV, "").split(",")):
        register_plugin(_instantiate(_load_reference(ref), ref))
    _discovered = True


def plugins() -> dict[str, DomainPlugin]:
    discover_plugins()
    return dict(_REGISTRY)


def get_plugin(name: str) -> DomainPlugin:
    registry = plugins()
    if name not in registry:
        raise PluginError(f"no plugin for domain {name!r} (known: {sorted(registry)})")
    return registry[name]


def spec_models() -> dict[str, type[SpecBase]]:
    return {name: p.spec_model for name, p in plugins().items()}
