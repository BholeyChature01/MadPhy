"""The design object a plugin returns: an ordered design card plus provenance and flags."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, SerializeAsAny, model_validator

from madphy.core.provenance import Flag, FlagSeverity, NotComputed, ProvenanceGraph, Value
from madphy.core.spec import SpecBase

__all__ = ["TIER_GATES", "CardEntry", "Design", "TierClaim"]

CardEntry = Value | NotComputed


class TierClaim(StrEnum):
    """Capability tier (principles §2). Only ``NONE`` can be claimed until gate evidence exists."""

    NONE = "none"
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"


TIER_GATES: dict[TierClaim, str] = {
    TierClaim.NONE: "No tier claimed.",
    TierClaim.T0: "Analytical design; benchmark suite passes against published data.",
    TierClaim.T1: "Complete engine geometry; geometry validity and 1D thermal/hydraulic/"
    "structural checks pass with margins.",
    TierClaim.T2: "Manufacturing-ready; AM rule checker passes and an external reviewer or "
    "manufacturer confirms printability.",
    TierClaim.T3: "Experimentally validated; predictions compared with cold-flow and/or "
    "hot-fire data, errors reported.",
}


class Design(BaseModel):
    """Result of ``plugin.design(spec)``.

    Every :class:`Value` on the card must be a node of ``graph``, so each number traces back
    to the spec and to cited models.
    """

    model_config = ConfigDict(extra="forbid")

    plugin: str
    spec: SerializeAsAny[SpecBase]
    graph: ProvenanceGraph = Field(default_factory=ProvenanceGraph)
    card: dict[str, CardEntry] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)
    tier_claim: TierClaim = TierClaim.NONE

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.tier_claim is not TierClaim.NONE:
            raise ValueError(
                f"tier claim {self.tier_claim.value} requires gate evidence "
                "(principles §2); no evidence mechanism exists yet, so only 'none' is allowed"
            )
        self._check_card_in_graph()
        return self

    def _check_card_in_graph(self) -> None:
        ids = {v.id for v in self.graph.values()}
        for key, entry in self.card.items():
            if isinstance(entry, Value) and entry.id not in ids:
                raise ValueError(f"card entry {key!r} is not in the provenance graph")

    @classmethod
    def start(cls, plugin: str, spec: SpecBase) -> Design:
        """Begin a design, flagging every spec default that was used."""
        flags = [
            Flag(
                severity=FlagSeverity.INFO,
                code="DEFAULT_USED",
                message=f"spec field {path!r} not given; schema default used",
                subject=f"spec.{path}",
            )
            for path in spec.defaults_used()
        ]
        return cls(plugin=plugin, spec=spec, flags=flags)

    def put(self, key: str, entry: CardEntry) -> CardEntry:
        """Place a value (which must already be in the graph) or a NotComputed on the card."""
        if key in self.card:
            raise ValueError(f"card entry {key!r} already set")
        self.card[key] = entry
        self._check_card_in_graph()
        return entry

    def not_computed(self, key: str, reason: str, *missing: str) -> NotComputed:
        entry = NotComputed(reason=reason, missing=missing)
        self.put(key, entry)
        return entry

    def all_flags(self) -> list[Flag]:
        """Design-level and value-level flags, de-duplicated by (code, subject), errors first."""
        seen: set[tuple[str, str | None]] = set()
        out: list[Flag] = []
        for f in [*self.flags, *self.graph.flags()]:
            key = (f.code, f.subject)
            if key not in seen:
                seen.add(key)
                out.append(f)
        order = {FlagSeverity.ERROR: 0, FlagSeverity.WARNING: 1, FlagSeverity.INFO: 2}
        return sorted(out, key=lambda f: order[f.severity])
