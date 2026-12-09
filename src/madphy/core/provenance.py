"""Provenance: where every number came from (CLAUDE.md §4, §5; ADR-0002).

Hybrid design (ADR-0002):

* **Physics functions stay pure.** They take and return pint quantities and are decorated with
  :func:`model`. The decorator attaches a :class:`ModelInfo` (source with citations, fidelity,
  input/output dimensionality, validity ranges, assumptions, uncertainty). On every call it
  checks dimensions and validity ranges. A direct call never loses unit safety, but it carries
  no provenance.
* **Values that reach a design carry provenance.** :meth:`ProvenanceGraph.evaluate` runs a model
  on :class:`Value` inputs and returns a new :class:`Value`. That Value links to its parents by
  id, so the whole computation forms a DAG that can be serialized.
* **Ids are content hashes** of the quantity and its provenance (not the run time). Re-running
  the same spec therefore reproduces the same ids, and a tampered file fails to load.
* :class:`NotComputed` is the explicit "not computed" result required by principle 1.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import json
from collections.abc import Callable, Iterable, Mapping
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, StringConstraints, model_validator

from madphy.core.errors import OutOfRangeError, ProvenanceError, UnitError
from madphy.core.units import (
    Quantity,
    QuantityAnnotation,
    quantity_to_dict,
    require_dimensionality,
)

__all__ = [
    "MODELS",
    "Citation",
    "Fidelity",
    "Flag",
    "FlagSeverity",
    "ModelFunction",
    "ModelInfo",
    "NotComputed",
    "Provenance",
    "ProvenanceGraph",
    "RangePolicy",
    "Source",
    "SourceKind",
    "Uncertainty",
    "ValidRange",
    "Value",
    "get_model_info",
    "model",
]

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
AnyQuantity = Annotated[Quantity, QuantityAnnotation(allow_array=True)]
OptionValue = str | int | float | bool

_FROZEN = ConfigDict(frozen=True, extra="forbid")


# --- citations and sources ------------------------------------------------------------------


class Citation(BaseModel):
    """A public, citable reference (CLAUDE.md §3). ``locator`` is the section, equation or table."""

    model_config = _FROZEN

    key: NonEmptyStr
    authors: NonEmptyStr
    title: NonEmptyStr
    year: int | None = None
    publisher: str | None = None
    locator: str | None = None
    doi: str | None = None
    url: str | None = None

    def short(self) -> str:
        """Return a one-line human-readable reference."""
        parts = [f"{self.authors} ({self.year})" if self.year else self.authors, self.title]
        parts += [p for p in (self.publisher, self.locator) if p]
        if self.doi:
            parts.append(f"doi:{self.doi}")
        return ". ".join(parts)


class SourceKind(StrEnum):
    """What kind of thing produced a value."""

    EQUATION = "equation"
    """A documented equation or correlation implemented in MadPhy (must be cited)."""
    LIBRARY = "library"
    """An external library call (name and installed version recorded automatically)."""
    SPEC_INPUT = "spec_input"
    """A value the user wrote in the spec."""
    DEFAULT = "default"
    """A spec field the user left at its schema default (always flagged)."""
    CONSTANT = "constant"
    """A physical constant (must be cited or carry a source note)."""
    SETTING = "setting"
    """A numerical setting chosen by the code (an evaluation grid), not physics; has a note."""
    MEASUREMENT = "measurement"
    """Test data (Phase 8; must be cited or carry a source note)."""


class Source(BaseModel):
    """The origin of a value or model."""

    model_config = _FROZEN

    kind: SourceKind
    name: NonEmptyStr
    citations: tuple[Citation, ...] = ()
    library: str | None = None
    library_version: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _check_requirements(self) -> Self:
        if self.kind is SourceKind.EQUATION and not self.citations:
            raise ValueError(f"EQUATION source {self.name!r} needs at least one citation (§3)")
        if self.kind is SourceKind.LIBRARY and not (self.library and self.library_version):
            raise ValueError(f"LIBRARY source {self.name!r} needs library and library_version")
        if self.kind in (SourceKind.CONSTANT, SourceKind.MEASUREMENT, SourceKind.SETTING) and not (
            self.citations or (self.note and self.note.strip())
        ):
            raise ValueError(f"{self.kind.value} source {self.name!r} needs a citation or note")
        return self

    @classmethod
    def from_library(
        cls, package: str, *, function: str, citations: Iterable[Citation] = ()
    ) -> Source:
        """Build a LIBRARY source, recording the installed version of ``package``."""
        try:
            ver = version(package)
        except PackageNotFoundError as exc:
            raise ProvenanceError(f"library {package!r} is not installed") from exc
        return cls(
            kind=SourceKind.LIBRARY,
            name=f"{package}.{function}",
            citations=tuple(citations),
            library=package,
            library_version=ver,
        )

    def describe(self) -> str:
        """Return a short human-readable description."""
        if self.kind is SourceKind.LIBRARY:
            return f"{self.name} ({self.library} {self.library_version})"
        if self.citations:
            return f"{self.name}: " + "; ".join(c.short() for c in self.citations)
        if self.note:
            return f"{self.name}: {self.note}"
        return f"{self.name} ({self.kind.value})"


# --- fidelity, uncertainty, ranges, flags ---------------------------------------------------


class Fidelity(StrEnum):
    """Model fidelity level. Definitions: ``docs/theory/fidelity_levels.md``."""

    L0 = "L0"
    """Analytical or closed-form (e.g. isentropic relations, thin-wall stress)."""
    L1 = "L1"
    """Quasi-1D numerical (e.g. axial marching thermal model, 1D channel flow)."""
    L2 = "L2"
    """Reduced multi-dimensional (e.g. method of characteristics, axisymmetric solvers)."""
    L3 = "L3"
    """Full 3D numerical simulation (CFD/FEA), usually user-run and imported."""


class Uncertainty(BaseModel):
    """Uncertainty statement. The default is explicitly ``unquantified`` (CLAUDE.md §4.3)."""

    model_config = _FROZEN

    kind: Literal["unquantified", "relative", "absolute"] = "unquantified"
    rel: float | None = Field(default=None, gt=0)
    abs_value: AnyQuantity | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.kind == "unquantified":
            if self.rel is not None or self.abs_value is not None:
                raise ValueError("unquantified uncertainty must not carry a bound")
            return self
        if not (self.basis and self.basis.strip()):
            raise ValueError(f"{self.kind} uncertainty needs a basis (source of the bound)")
        if self.kind == "relative" and self.rel is None:
            raise ValueError("relative uncertainty needs rel > 0")
        if self.kind == "absolute" and self.abs_value is None:
            raise ValueError("absolute uncertainty needs abs_value")
        return self

    @classmethod
    def relative(cls, fraction: float, *, basis: str) -> Uncertainty:
        return cls(kind="relative", rel=fraction, basis=basis)

    @classmethod
    def absolute(cls, bound: Quantity, *, basis: str) -> Uncertainty:
        return cls(kind="absolute", abs_value=bound, basis=basis)

    def describe(self) -> str:
        if self.kind == "relative":
            return f"±{self.rel:.3g} relative ({self.basis})"
        if self.kind == "absolute":
            return f"±{self.abs_value:~P} ({self.basis})"
        return "unquantified"


class ValidRange(BaseModel):
    """Closed validity interval for one model input. Either bound may be open (None)."""

    model_config = _FROZEN

    min: AnyQuantity | None = None
    max: AnyQuantity | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("ValidRange needs at least one bound")
        if self.min is not None and self.max is not None:
            if self.min.dimensionality != self.max.dimensionality:
                raise ValueError("ValidRange bounds have different dimensionality")
            if self.min > self.max:
                raise ValueError("ValidRange min is greater than max")
        return self

    def contains(self, q: Quantity) -> bool:
        ref = self.min if self.min is not None else self.max
        assert ref is not None
        if q.dimensionality != ref.dimensionality:
            raise UnitError(f"cannot compare {q!r} with range bounds of {ref.dimensionality}")
        return (self.min is None or q >= self.min) and (self.max is None or q <= self.max)

    def describe(self) -> str:
        lo = f"{self.min:~P}" if self.min is not None else "-inf"
        hi = f"{self.max:~P}" if self.max is not None else "+inf"
        return f"[{lo}, {hi}]"


class FlagSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class Flag(BaseModel):
    """Something the report must show prominently (CLAUDE.md §15 "Flag, don't hide")."""

    model_config = _FROZEN

    severity: FlagSeverity
    code: NonEmptyStr
    message: NonEmptyStr
    subject: str | None = None


class RangePolicy(StrEnum):
    """What :meth:`ProvenanceGraph.evaluate` does when an input is outside a model's range."""

    RAISE = "raise"
    FLAG = "flag"


# --- models ---------------------------------------------------------------------------------


class ModelInfo(BaseModel):
    """Declared metadata of a physics model (attached by :func:`model`)."""

    model_config = _FROZEN

    name: NonEmptyStr
    source: Source
    fidelity: Fidelity
    inputs: dict[str, str]
    options: tuple[str, ...] = ()
    output: str
    assumptions: tuple[str, ...] = ()
    valid_ranges: dict[str, ValidRange] = Field(default_factory=dict)
    uncertainty: Uncertainty = Field(default_factory=Uncertainty)


_RESERVED_PARAMS = frozenset({"policy"})


MODELS: dict[str, ModelFunction[...]] = {}
"""Every model created so far, by source name (first one wins): lets a viewer show the formula
(the model's docstring) behind a provenance node."""


class ModelFunction[**P]:
    """A physics function wrapped by :func:`model`. Call it like the original function."""

    def __init__(self, fn: Callable[P, Quantity], info: ModelInfo) -> None:
        self._raw: Callable[..., Quantity] = fn
        self._signature = inspect.signature(fn)
        self.info = info
        functools.update_wrapper(self, fn)
        MODELS.setdefault(info.source.name, self)

    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> Quantity:
        bound = self._signature.bind(*args, **kwargs)
        bound.apply_defaults()
        result, _ = self.invoke(dict(bound.arguments), enforce_ranges=True)
        return result

    def bind(self, kwargs: Mapping[str, Any]) -> dict[str, Any]:
        """Bind keyword arguments to the signature (applying defaults)."""
        bound = self._signature.bind(**kwargs)
        bound.apply_defaults()
        return dict(bound.arguments)

    def invoke(
        self, arguments: Mapping[str, Any], *, enforce_ranges: bool
    ) -> tuple[Quantity, list[Flag]]:
        """Check inputs, run the function, check its output. Returns ``(result, flags)``."""
        info = self.info
        for name, dim in info.inputs.items():
            try:
                require_dimensionality(arguments[name], dim)
            except UnitError as exc:
                raise UnitError(f"input {name!r} of model {info.name!r}: {exc}") from exc
        flags: list[Flag] = []
        for name, rng in info.valid_ranges.items():
            q = arguments[name]
            if not rng.contains(q):
                msg = (
                    f"input {name!r} = {q:~P} is outside the valid range {rng.describe()} "
                    f"of model {info.name!r}"
                )
                if enforce_ranges:
                    raise OutOfRangeError(msg)
                flags.append(
                    Flag(
                        severity=FlagSeverity.WARNING,
                        code="OUT_OF_RANGE",
                        message=msg,
                        subject=info.name,
                    )
                )
        result = self._raw(**arguments)
        try:
            require_dimensionality(result, info.output)
        except UnitError as exc:
            raise UnitError(f"output of model {info.name!r}: {exc}") from exc
        return result, flags


def model[**P](
    *,
    source: Source,
    fidelity: Fidelity,
    inputs: Mapping[str, str],
    output: str,
    options: Iterable[str] = (),
    assumptions: Iterable[str] = (),
    valid_ranges: Mapping[str, ValidRange] | None = None,
    uncertainty: Uncertainty | None = None,
) -> Callable[[Callable[P, Quantity]], ModelFunction[P]]:
    """Declare a pure physics function as a cited model.

    Every parameter must be declared either in ``inputs`` (name -> pint dimensionality, value
    must be a Quantity) or in ``options`` (non-physical settings such as a propellant name).

    Raises:
        ProvenanceError: the source is not an EQUATION/LIBRARY, or the declared parameters do
            not match the function signature.
    """
    if source.kind not in (SourceKind.EQUATION, SourceKind.LIBRARY):
        raise ProvenanceError(
            f"a model's source must be EQUATION or LIBRARY, got {source.kind.value}"
        )
    option_names = tuple(options)
    ranges = dict(valid_ranges or {})

    def decorate(fn: Callable[P, Quantity]) -> ModelFunction[P]:
        params = set(inspect.signature(fn).parameters)
        declared = set(inputs) | set(option_names)
        if undeclared := params - declared:
            raise ProvenanceError(f"model {fn.__qualname__}: undeclared parameters {undeclared}")
        if extra := declared - params:
            raise ProvenanceError(f"model {fn.__qualname__}: {extra} is not a parameter")
        if reserved := params & _RESERVED_PARAMS:
            raise ProvenanceError(f"model {fn.__qualname__}: reserved parameter names {reserved}")
        if bad := set(ranges) - set(inputs):
            raise ProvenanceError(f"model {fn.__qualname__}: ranges for non-inputs {bad}")
        info = ModelInfo(
            name=f"{fn.__module__}.{fn.__qualname__}",
            source=source,
            fidelity=fidelity,
            inputs=dict(inputs),
            options=option_names,
            output=output,
            assumptions=tuple(assumptions),
            valid_ranges=ranges,
            uncertainty=uncertainty or Uncertainty(),
        )
        return ModelFunction(fn, info)

    return decorate


def get_model_info(fn: object) -> ModelInfo:
    """Return the :class:`ModelInfo` of a function decorated with :func:`model`."""
    if isinstance(fn, ModelFunction):
        return fn.info
    raise ProvenanceError(f"{fn!r} is not a @model-decorated function")


# --- values ---------------------------------------------------------------------------------


class Provenance(BaseModel):
    """Everything needed to trace one value back to its sources."""

    model_config = _FROZEN

    id: str
    source: Source
    fidelity: Fidelity | None
    inputs: dict[str, str] = Field(default_factory=dict)
    options: dict[str, OptionValue] = Field(default_factory=dict)
    assumptions: tuple[str, ...] = ()
    valid_ranges: dict[str, ValidRange] = Field(default_factory=dict)
    uncertainty: Uncertainty = Field(default_factory=Uncertainty)
    flags: tuple[Flag, ...] = ()


def _content_id(quantity: Quantity, provenance_fields: Mapping[str, Any]) -> str:
    payload = {
        "quantity": quantity_to_dict(quantity),
        "provenance": provenance_fields,
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


class Value(BaseModel):
    """A quantity together with its provenance. Build these through :class:`ProvenanceGraph`."""

    model_config = _FROZEN

    kind: Literal["value"] = "value"
    quantity: AnyQuantity
    provenance: Provenance

    @model_validator(mode="after")
    def _check_id(self) -> Self:
        expected = _content_id(
            self.quantity, self.provenance.model_dump(mode="json", exclude={"id"})
        )
        if self.provenance.id != expected:
            raise ValueError(
                f"provenance id {self.provenance.id!r} does not match content ({expected!r}); "
                "the value or its provenance was modified"
            )
        return self

    @property
    def id(self) -> str:
        return self.provenance.id

    @classmethod
    def create(cls, quantity: Quantity, **provenance_fields: Any) -> Value:
        """Build a Value, computing its content id."""
        draft = Provenance(id="", **provenance_fields)
        pid = _content_id(quantity, draft.model_dump(mode="json", exclude={"id"}))
        return cls(quantity=quantity, provenance=draft.model_copy(update={"id": pid}))


class NotComputed(BaseModel):
    """Explicit "not computed" result (CLAUDE.md §4.1). Never replaced by a guess."""

    model_config = _FROZEN

    kind: Literal["not_computed"] = "not_computed"
    reason: NonEmptyStr
    missing: tuple[str, ...] = ()


class ProvenanceGraph(BaseModel):
    """Append-only DAG of :class:`Value` nodes, in insertion (topological) order."""

    model_config = ConfigDict(extra="forbid")

    nodes: list[Value] = Field(default_factory=list)
    _index_cache: dict[str, Value] | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _check_dag(self) -> Self:
        seen: set[str] = set()
        for node in self.nodes:
            if node.id in seen:
                raise ValueError(f"duplicate node id {node.id}")
            missing = set(node.provenance.inputs.values()) - seen
            if missing:
                raise ValueError(f"node {node.id} references unknown or later parents {missing}")
            seen.add(node.id)
        return self

    def _index(self) -> dict[str, Value]:
        if self._index_cache is None:
            self._index_cache = {v.id: v for v in self.nodes}
        return self._index_cache

    def add(self, value: Value) -> Value:
        """Add a value whose parents are already in the graph. Adding it again is a no-op."""
        index = self._index()
        if value.id in index:
            return index[value.id]
        missing = set(value.provenance.inputs.values()) - set(index)
        if missing:
            raise ProvenanceError(f"parents {missing} of value {value.id} are not in this graph")
        self.nodes.append(value)
        index[value.id] = value
        return value

    def get(self, value_id: str) -> Value:
        return self._index()[value_id]

    def values(self) -> tuple[Value, ...]:
        return tuple(self.nodes)

    def ancestors(self, value_id: str) -> set[str]:
        out: set[str] = set()
        stack = list(self.get(value_id).provenance.inputs.values())
        while stack:
            vid = stack.pop()
            if vid not in out:
                out.add(vid)
                stack.extend(self.get(vid).provenance.inputs.values())
        return out

    def flags(self) -> list[Flag]:
        return [f for v in self.nodes for f in v.provenance.flags]

    # -- constructors ------------------------------------------------------------------

    def spec_input(self, name: str, quantity: Quantity, *, defaulted: bool = False) -> Value:
        """Record a quantity taken from the spec (flagged if it is a schema default).

        A list-valued quantity is allowed: a spec table column (for example cooling stations).
        """
        quantity = QuantityAnnotation(allow_array=True).validate(quantity)  # units, finite
        flags: tuple[Flag, ...] = ()
        if defaulted:
            flags = (
                Flag(
                    severity=FlagSeverity.INFO,
                    code="DEFAULT_USED",
                    message=f"spec field {name!r} not given; schema default {quantity:~P} used",
                    subject=f"spec.{name}",
                ),
            )
        kind = SourceKind.DEFAULT if defaulted else SourceKind.SPEC_INPUT
        src = Source(kind=kind, name=f"spec.{name}")
        return self.add(Value.create(quantity, source=src, fidelity=None, flags=flags))

    def constant(self, name: str, quantity: Quantity, *, note: str) -> Value:
        """Record a physical constant with its source note."""
        src = Source(kind=SourceKind.CONSTANT, name=name, note=note)
        return self.add(Value.create(quantity, source=src, fidelity=None))

    def setting(self, name: str, quantity: Quantity, *, note: str) -> Value:
        """Record a numerical setting (for example an evaluation grid) with its reason."""
        quantity = QuantityAnnotation(allow_array=True).validate(quantity)
        src = Source(kind=SourceKind.SETTING, name=name, note=note)
        return self.add(Value.create(quantity, source=src, fidelity=None))

    def evaluate(
        self,
        fn: ModelFunction[Any],
        *,
        policy: RangePolicy = RangePolicy.RAISE,
        **kwargs: Any,
    ) -> Value:
        """Run a model on Values from this graph and record the result with provenance."""
        info = get_model_info(fn)
        index = self._index()
        parents: dict[str, str] = {}
        call_args: dict[str, Any] = {}
        for name, arg in kwargs.items():
            if name in info.inputs:
                if not isinstance(arg, Value):
                    raise ProvenanceError(
                        f"input {name!r} of model {info.name!r} must be a Value from this graph, "
                        f"got {type(arg).__name__}"
                    )
                if index.get(arg.id) != arg:
                    raise ProvenanceError(f"input {name!r} ({arg.id}) is not in this graph")
                parents[name] = arg.id
                call_args[name] = arg.quantity
            else:
                if not isinstance(arg, str | int | float | bool):
                    raise ProvenanceError(
                        f"option {name!r} of model {info.name!r} must be str/int/float/bool"
                    )
                call_args[name] = arg
        bound = fn.bind(call_args)
        result, flags = fn.invoke(bound, enforce_ranges=policy is RangePolicy.RAISE)
        value = Value.create(
            result,
            source=info.source,
            fidelity=info.fidelity,
            inputs=parents,
            options={k: v for k, v in bound.items() if k in info.options},
            assumptions=info.assumptions,
            valid_ranges=info.valid_ranges,
            uncertainty=info.uncertainty,
            flags=tuple(flags),
        )
        return self.add(value)
