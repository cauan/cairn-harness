#!/usr/bin/env python3
"""Entry point for the Cairn companion validator (a separate checking tool outside the 5 distribution files). Usage: python3 tools/cairn_check.py --help"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cairncheck.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
