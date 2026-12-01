# -*- coding: utf-8 -*-
"""Гарантирует, что корень проекта попадает в sys.path для pytest."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
