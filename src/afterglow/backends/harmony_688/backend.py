"""The Harmony 688 and 670 backend: not yet able to import or build.

The configuration can be read and written (bmbm.py), but nothing turns one into a project
or a project into one yet, and no remote profile names this backend. Both entry points
refuse rather than produce something no 688 has run.

Format reference: docs/harmony_688/README.md
"""
from __future__ import annotations

from ..contracts import BuildResult, ImportResult

NOT_YET = ("the Harmony 688 and 670 can be read and written byte for byte, but importing "
           "a project from one and building one from a project are not done yet")


def import_project(source, profile, context) -> ImportResult:
    raise NotImplementedError(NOT_YET)


def build_project(project, profile, context) -> BuildResult:
    raise NotImplementedError(NOT_YET)
