"""SkilLab-RAID: an interview for people who have never used an AI, turned into a style-twin seed profile."""

from __future__ import annotations

__version__ = "0.1.0"

from .interview import Interview
from .resume_decryptor import decrypt as decrypt_resume
from .service import Service

__all__ = ["Interview", "Service", "decrypt_resume", "__version__"]
