"""Roles are explicit even when all three fields refer to surfaces."""
from enum import StrEnum


class SurfaceRole(StrEnum):
    ORIGINAL = "original"
    REPAIRED = "repaired"
    FOAM_DESIGN = "foam_design"
