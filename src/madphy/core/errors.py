"""Exception hierarchy for MadPhy.

Every error MadPhy raises on purpose derives from :class:`MadPhyError`, so callers can tell
framework failures apart from bugs. Errors that signal bad *input* also derive from
:class:`ValueError`. That lets pydantic turn them into ``ValidationError`` inside spec
validators.
"""

from __future__ import annotations


class MadPhyError(Exception):
    """Base class for all intentional MadPhy errors."""


class UnitError(MadPhyError, ValueError):
    """A value is missing units, has the wrong dimensionality, or is not finite."""


class SpecError(MadPhyError, ValueError):
    """A specification is malformed, inconsistent, or names an unknown domain."""


class OutOfRangeError(MadPhyError, ValueError):
    """A model was called outside its declared (cited) validity range."""


class ProvenanceError(MadPhyError):
    """A model or value is missing required provenance (for example, a citation)."""


class PluginError(MadPhyError):
    """A domain plugin is missing, duplicated, or does not satisfy the plugin interface."""


class VerificationError(MadPhyError):
    """The verification engine itself was misused (for example, a duplicate check id)."""


class RunError(MadPhyError):
    """A run directory is missing, incomplete, or not reproducible."""


class GeometryError(MadPhyError):
    """A geometry build cannot run or failed (for example, over the memory budget)."""
