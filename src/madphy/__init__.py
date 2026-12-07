"""MadPhy: an open-source computational engineering framework.

Outputs are design aids, not safety certifications (see CLAUDE.md §14).
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("madphy")
except PackageNotFoundError:  # pragma: no cover - only when running from a bare checkout
    __version__ = "0+unknown"

__all__ = ["__version__"]
