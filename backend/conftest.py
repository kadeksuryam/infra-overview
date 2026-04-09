"""Test configuration for the Django backend.

Forces the Django settings module so `python -m pytest backend/tests` works
without needing to set DJANGO_SETTINGS_MODULE in the environment, and adds
backend/ to sys.path so test modules can do `from core.dtos import ...`.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "overview.settings")
