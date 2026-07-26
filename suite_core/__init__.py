"""Shared operational core for gatekeeper-suite.

The package is dependency-free and is used by the installer, administrative CLI,
Governor hooks, diagnostics, recovery, and support tooling.
"""
from .constants import SCHEMA_VERSION, SUITE_VERSION

__all__ = ["SCHEMA_VERSION", "SUITE_VERSION"]
