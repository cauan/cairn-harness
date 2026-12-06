"""Project data reading layer (adapter). Reads from the filesystem or Git objects (read-only)."""
from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import yamlio


class Source:
    """Reads raw bytes and interprets them as UTF-8. Does not change newlines (enumeration via splitlines treats LF and CRLF the same)."""

    label = "source"

    def __init__(self) -> None:
        self.undecodable: set[str] = set()

    def read_bytes(self, path: str) -> bytes | None:
        raise NotImplementedError

    def read(self, path: str) -> str | None:
        data = self.read_bytes(path)
        if data is None:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            self.undecodable.add(path)  # artifacts that are not UTF-8 text are not normalized or enumerated
            return None

    def list(self, root: str) -> list[str]:
        raise NotImplementedError


class FsSource(Source):
    def __init__(self, root: Path):
        super().__init__()
        self.root = Path(root).resolve()
        self.label = f"fs:{self.root.name}"

    def _path(self, path: str) -> Path | None:
        rel = PurePosixPath(path)
        if rel.is_absolute() or ".." in rel.parts:
            return None
        target = (self.root / rel).resolve()
        return target if str(target).startswith(str(self.root)) else None

    def read_bytes(self, path: str) -> bytes | None:
        target = self._path(path)
        if target is None or not target.is_file():
            return None
        return target.read_bytes()

    def list(self, root: str) -> list[str]:
        base = self._path(root)
        if base is None or not base.is_dir():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file())


class GitSource(Source):
    """Uses only `git show <rev>:<path>`. Does not change the working tree."""

    def __init__(self, repo: Path, rev: str):
        super().__init__()
        self.repo = Path(repo)
        self.rev = rev
        self.label = f"git:{rev}"
        self._cache: dict[str, bytes | None] = {}

    def read_bytes(self, path: str) -> bytes | None:
        if path not in self._cache:
            result = subprocess.run(
                ["git", "-C", str(self.repo), "show", f"{self.rev}:{path}"],
                capture_output=True,
            )
            self._cache[path] = result.stdout if result.returncode == 0 else None
        return self._cache[path]

    def list(self, root: str) -> list[str]:
        result = subprocess.run(
            ["git", "-C", str(self.repo), "ls-tree", "-r", "-z", "--name-only", self.rev, root],
            capture_output=True,
        )
        # -z: receives non-ASCII and whitespace paths verbatim, without quoting
        return sorted(p.decode() for p in result.stdout.split(b"\0") if p) if result.returncode == 0 else []


@dataclass
class Document:
    path: str
    text: str | None
    data: Any = None
    error: str | None = None


@dataclass
class Project:
    source: Source
    task_root: str = ".harness/tasks"
    content_id: str | None = None
    contracts: dict[str, dict] = field(default_factory=dict)
    documents: dict[str, Document] = field(default_factory=dict)

    def load(self, path: str) -> Document:
        if path not in self.documents:
            text = self.source.read(path)
            if text is None:
                reason = "not UTF-8 text" if path in self.source.undecodable else "file missing"
                self.documents[path] = Document(path, None, None, reason)
            else:
                data, error = yamlio.load(text)
                self.documents[path] = Document(path, text, data, error)
        return self.documents[path]


def contract_version(contract: dict | None) -> int:
    if not isinstance(contract, dict):
        return 0
    value = contract.get("contract_version")
    return value if isinstance(value, int) else 0


def open_project(source: Source, extra_contracts: dict[str, dict] | None = None) -> tuple[Project, list[str]]:
    """Reads project.yaml, distribution.yaml, and core.yaml to build the contract list."""
    project = Project(source)
    notes: list[str] = []
    config = project.load(".harness/project.yaml")
    if isinstance(config.data, dict) and isinstance(config.data.get("task_root"), str):
        project.task_root = config.data["task_root"]
    distribution = project.load(".harness/distribution.yaml")
    if isinstance(distribution.data, dict):
        project.content_id = distribution.data.get("content_id")
    core = project.load(".harness/core.yaml")
    if isinstance(core.data, dict) and project.content_id:
        project.contracts[project.content_id] = core.data
    elif core.data is None:
        notes.append("failed to read the project core.yaml")
    for content_id, contract in (extra_contracts or {}).items():
        project.contracts[content_id] = contract
    return project, notes


def text_digests(data: bytes) -> dict[str, str]:
    """Hash of the bytes and of newline-equivalence notations.

    CRLF→LF (`lf`) and its LF→CRLF (`crlf`) notations are added only when the data is UTF-8 text
    and no lone CR remains after CRLF→LF. Files mixing LF and CRLF become equivalent under the `lf`
    notation. Lone CR (e.g. `\r\r\n`), BOM, trailing newline, and other bytes are left unchanged.
    If the data is not UTF-8, only the raw byte hash (`raw`) is produced.
    """
    digests = {"raw": hashlib.sha256(data).hexdigest()}
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return digests
    lf = data.replace(b"\r\n", b"\n")  # in UTF-8, CR and LF bytes never appear inside multi-byte characters
    if b"\r" in lf:
        return digests  # with a lone CR, the difference cannot be attributed to newline notation alone
    digests["lf"] = hashlib.sha256(lf).hexdigest()
    digests["crlf"] = hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest()
    return digests
