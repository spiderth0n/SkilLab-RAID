"""SkilLab-RAID: an interview for people who have never used an AI, turned into a style-twin seed profile."""

from __future__ import annotations

__version__ = "0.1.0"

from .interview import Interview
from .service import Service

__all__ = ["Interview", "Service", "__version__"]
