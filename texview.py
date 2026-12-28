#!/usr/bin/env python3
"""Portable entry point. Keep the implementation in scripts/texview.py."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

spec = spec_from_file_location(__name__, Path(__file__).resolve().parent / "scripts" / "texview.py")
module = module_from_spec(spec)
sys.modules[__name__] = module
spec.loader.exec_module(module)
