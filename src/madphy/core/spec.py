"""Spec base class and JSON loader.

A spec is the single input to a design run (principles §5). Domain plugins subclass
:class:`SpecBase`, set ``DOMAIN`` and ``SCHEMA_VERSION`` and add their fields. Specs are
frozen, reject unknown fields, and must declare ``schema_version`` and ``domain`` explicitly.

Only JSON specs are read for now; YAML support would need a new dependency (not approved yet).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, model_validator

from madphy.core.errors import SpecError

__all__ = ["SpecBase", "format_validation_error", "load_spec"]

SpecName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
_METADATA_FIELDS = frozenset({"schema_version", "domain", "name", "description"})


class SpecBase(BaseModel):
    """Base class for every domain spec."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    DOMAIN: ClassVar[str] = ""
    SCHEMA_VERSION: ClassVar[str] = ""

    schema_version: str
    domain: str
    name: SpecName
    description: str = ""

    @model_validator(mode="after")
    def _check_header(self) -> Self:
        cls = type(self)
        if self.schema_version != cls.SCHEMA_VERSION:
            raise ValueError(
                f"schema_version {self.schema_version!r} is not supported by {cls.__name__} "
                f"(expected {cls.SCHEMA_VERSION!r})"
            )
        if self.domain != cls.DOMAIN:
            raise ValueError(
                f"domain {self.domain!r} does not match {cls.__name__} ({cls.DOMAIN!r})"
            )
        return self

    def defaults_used(self) -> list[str]:
        """Dotted paths of fields left at their schema default (reported as flags, §15)."""
        return _defaults_used(self, prefix="", skip=_METADATA_FIELDS)

    def canonical_json(self) -> str:
        """Deterministic JSON of the fully-resolved spec (defaults included)."""
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def spec_hash(self) -> str:
        """SHA-256 of :meth:`canonical_json`."""
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


def _defaults_used(model: BaseModel, *, prefix: str, skip: frozenset[str]) -> list[str]:
    out: list[str] = []
    for field in type(model).model_fields:
        if field in skip:
            continue
        path = f"{prefix}{field}"
        if field not in model.model_fields_set:
            out.append(path)
            continue
        value = getattr(model, field)
        if isinstance(value, BaseModel):
            out += _defaults_used(value, prefix=f"{path}.", skip=frozenset())
    return out


def format_validation_error(exc: ValidationError) -> str:
    """Render a pydantic error as ``field.path: message`` lines."""
    lines = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "<spec>"
        lines.append(f"  {loc}: {err['msg']}")
    return "\n".join(lines)


def load_spec(
    path: str | Path, *, spec_models: Mapping[str, type[SpecBase]] | None = None
) -> SpecBase:
    """Read a JSON spec and validate it with the spec model of its ``domain``.

    ``spec_models`` maps domain names to spec classes. It defaults to the registered plugins.

    Raises:
        SpecError: the file is missing, is not JSON, names an unknown domain, or fails
            validation. The message names the offending fields.
    """
    p = Path(path)
    if p.suffix.lower() != ".json":
        raise SpecError(f"{p}: only JSON specs are supported (YAML support is not enabled)")
    if not p.is_file():
        raise SpecError(f"{p}: spec file not found")
    try:
        data: Any = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecError(
            f"{p}: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise SpecError(f"{p}: a spec must be a JSON object, got {type(data).__name__}")
    if spec_models is None:
        from madphy.core.plugin import spec_models as registered

        spec_models = registered()
    domain = data.get("domain")
    if not isinstance(domain, str):
        raise SpecError(f"{p}: missing or invalid 'domain' (known: {sorted(spec_models)})")
    if domain not in spec_models:
        raise SpecError(f"{p}: unknown domain {domain!r} (known: {sorted(spec_models)})")
    try:
        return spec_models[domain].model_validate(data)
    except ValidationError as exc:
        raise SpecError(f"{p}: invalid spec\n{format_validation_error(exc)}") from exc
