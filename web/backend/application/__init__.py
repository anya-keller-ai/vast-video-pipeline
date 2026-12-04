"""Application layer: starts the workbench backend."""

from __future__ import annotations

from ..features.api import run_workbench


def main() -> None:
    """Entry point of ``python -m web.backend``."""
    run_workbench()
