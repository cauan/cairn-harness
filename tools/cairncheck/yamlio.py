"""Reads only through a real YAML parser (ruamel.yaml, YAML 1.2). Does not reimplement YAML semantics."""
from __future__ import annotations

import io
import sys
from typing import Any

try:
    import ruamel.yaml as _ruamel
    from ruamel.yaml import YAML
except ImportError as error:  # pragma: no cover - environment notice
    # Environment errors exit with a call error (2), not mixed with contract defects (1).
    print("ruamel.yaml is required: python3 -m pip install -r tools/requirements-dev.txt", file=sys.stderr)
    raise SystemExit(2) from error

PARSER = {
    "name": "ruamel.yaml",
    "version": _ruamel.__version__,
    "yaml_version": "1.2",
    "loader": "safe(pure)",
}


def _loader() -> YAML:
    yaml = YAML(typ="safe", pure=True)
    yaml.version = (1, 2)
    yaml.allow_duplicate_keys = False
    return yaml


def load(text: str) -> tuple[Any, str | None]:
    """Returns (data, error). If there is an error, data is None."""
    try:
        return _loader().load(text), None
    except Exception as error:  # report parser error kinds as-is
        message = str(error).strip().splitlines()
        return None, f"{type(error).__name__}: {' '.join(message)[:400]}"


def dump(data: Any) -> str:
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    stream = io.StringIO()
    yaml.dump(data, stream)
    return stream.getvalue()
