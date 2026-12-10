"""MERIDIAN command-line package.

`main` is loaded lazily so that `python -m packages.cli.meridian` does not import
the module twice (which triggers a runpy RuntimeWarning).
"""

from __future__ import annotations

__all__ = ["main"]


def __getattr__(name: str):
    if name == "main":
        from .meridian import main

        return main
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
