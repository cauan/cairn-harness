"""Relocation ledger validation and old locator resolution (core.yaml artifact_lifecycle.relocation).

identity is computed the same way as Git object identifiers.
- File: git-blob = sha1("blob <len>\\0" + bytes)
- Directory: git-tree = a Git tree hash built from tracked + unignored files (working tree), or `git rev-parse <rev>:<path>`
The tool does not modify the ledger or files.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .lifecycle import covers, norm_path
from .project import FsSource, GitSource, Project

MAX_CHAIN = 16


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _tree_from_entries(entries: dict[str, tuple[str, str]]) -> str:
    """entries: relative path → (mode, sha). Builds nested trees and returns the root tree hash."""
    children: dict[str, dict] = {}
    for rel, value in entries.items():
        node = children
        parts = rel.split("/")
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
        node[parts[-1]] = value

    def build(node: dict) -> str:
        items = []
        for name, value in node.items():
            if name.endswith("/"):
                items.append((name[:-1], "40000", build(value), name))
            else:
                mode, sha = value
                items.append((name, mode, sha, name))
        # Git sorts as if directory names had a '/' appended.
        items.sort(key=lambda item: item[3].encode())
        body = b"".join(f"{mode} {name}".encode() + b"\0" + bytes.fromhex(sha) for name, mode, sha, _ in items)
        return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()

    return build(children)


def worktree_identity(root: Path, path: str) -> str | None:
    target = root / path
    if target.is_symlink():
        return "git-blob:" + blob_id(os.readlink(target).encode())
    if target.is_file():
        return "git-blob:" + blob_id(target.read_bytes())
    if not target.is_dir():
        return None
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z", "--", path],
                            capture_output=True)
    if listed.returncode != 0:
        return None
    entries: dict[str, tuple[str, str]] = {}
    prefix = norm_path(path) + "/"
    for raw in listed.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode()
        if not rel.startswith(prefix):
            continue
        full = root / rel
        if full.is_symlink():
            entries[rel[len(prefix):]] = ("120000", blob_id(os.readlink(full).encode()))
        elif full.is_file():
            mode = "100755" if os.access(full, os.X_OK) else "100644"
            entries[rel[len(prefix):]] = (mode, blob_id(full.read_bytes()))
    if not entries:
        return None
    return "git-tree:" + _tree_from_entries(entries)


def identity_of(project: Project, path: str) -> str | None:
    source = project.source
    if isinstance(source, GitSource):
        result = subprocess.run(["git", "-C", str(source.repo), "cat-file", "-t", f"{source.rev}:{path}"],
                                capture_output=True, text=True)
        if result.returncode != 0:
            return None
        kind = result.stdout.strip()
        sha = subprocess.run(["git", "-C", str(source.repo), "rev-parse", f"{source.rev}:{path}"],
                             capture_output=True, text=True).stdout.strip()
        return f"git-{kind}:{sha}" if kind in ("blob", "tree") else None
    if isinstance(source, FsSource):
        return worktree_identity(source.root, path)
    return None


def exists(project: Project, path: str) -> bool:
    source = project.source
    if isinstance(source, FsSource):
        return (source.root / path).exists()
    return identity_of(project, path) is not None


@dataclass
class LedgerReport:
    present: bool
    path: str
    entries: list[dict] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)  # {severity, code, where, message}

    def add(self, severity: str, code: str, where: str, message: str) -> None:
        self.findings.append({"severity": severity, "code": code, "where": where, "message": message})


def load_ledger(project: Project, ledger_path: str, contract: dict | None = None) -> LedgerReport:
    """Reads the ledger and validates it against the contract schema (relocation_ledger). Does not silently drop invalid entries (R5)."""
    report = LedgerReport(False, ledger_path)
    doc = project.load(ledger_path)
    if doc.text is None:
        return report
    report.present = True
    if doc.error or not isinstance(doc.data, dict):
        report.add("error", "relocation_ledger_unparseable", ledger_path, str(doc.error))
        return report
    if doc.data.get("kind") != "relocation_ledger":
        report.add("error", "relocation_ledger_kind", ledger_path, f"kind {doc.data.get('kind')!r}")
        return report
    if contract is not None and "relocation_ledger" in ((contract.get("schemas") or {}).get("document") or {}).get("definitions", {}):
        from . import schema
        errors = schema.validate_definition(contract, "relocation_ledger", doc.data)
        for error in errors:
            report.add("error", "relocation_ledger_schema", f"{ledger_path}{error.path}", error.message)
        if errors:
            return report  # no interpretation after a schema failure
    entries = doc.data.get("entries")
    if not isinstance(entries, list):
        report.add("error", "relocation_ledger_schema", f"{ledger_path}/entries", "entries is not a list")
        return report
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            report.add("error", "relocation_ledger_schema", f"{ledger_path}/entries/{index}", "entry is not a mapping")
    if any(f["severity"] == "error" for f in report.findings):
        return report
    report.entries = entries
    return report


def _moves_under(report: LedgerReport, path: str) -> list[dict]:
    """Entries whose from is under path (excluding path itself): part of a moved directory moved again."""
    path = norm_path(path)
    return [e for e in report.entries if norm_path(str(e.get("from") or "")).startswith(path + "/")]


def validate(project: Project, report: LedgerReport, check_identity: bool = True) -> None:
    seen_ids: set[str] = set()
    seen_from: dict[str, str] = {}
    for entry in report.entries:
        eid = str(entry.get("id"))
        where = f"{report.path}#{eid}"
        if eid in seen_ids:
            report.add("error", "relocation_duplicate_id", where, "duplicate ledger id")
        seen_ids.add(eid)
        src = norm_path(str(entry.get("from") or ""))
        if not src:
            report.add("error", "relocation_from_missing", where, "missing from")
            continue
        if src in seen_from:
            report.add("error", "relocation_duplicate_from", where, f"the same from also appears in {seen_from[src]}")
        seen_from[src] = eid
        kind, target = entry.get("kind"), entry.get("to")
        if kind == "move":
            if not isinstance(target, str) or not target:
                report.add("error", "relocation_target_missing", where, "move without a to")
                continue
            if norm_path(target) == src:
                report.add("error", "relocation_cycle", where, "from and to are the same")
            elif covers(src, norm_path(target)):
                # 7th review R7-03: a move into its own subtree is a cycle whose path extends without end
                report.add("error", "relocation_target_inside_source", where, f"to {target} is below from {src}")
        elif kind == "retire":
            if target is not None:
                report.add("error", "relocation_retire_with_target", where, "retire must have a null to")
            if not entry.get("retrievable_at"):
                report.add("error", "relocation_retire_unretrievable", where, "retire requires a retrieval location (retrievable_at)")
        else:
            report.add("error", "relocation_kind", where, f"kind {kind!r}")
    by_from = {norm_path(str(e.get("from") or "")): e for e in report.entries}
    # chain, cycle, target, identity. Each move's bytes must stay the same to the end of the chain (R1).
    for entry in report.entries:
        if entry.get("kind") != "move" or not isinstance(entry.get("to"), str):
            continue
        eid = str(entry.get("id"))
        where = f"{report.path}#{eid}"
        final, steps, problem = resolve(report, str(entry.get("from")))
        if problem:
            report.add("error", problem, where, f"chain resolution failed ({steps} steps)")
            continue
        target = norm_path(str(entry["to"]))
        follower = by_from.get(target)
        if follower is not None and follower.get("identity") != entry.get("identity"):
            report.add("error", "relocation_chain_identity_break", where,
                       f"the identity {follower.get('identity')} of the following entry {follower.get('id')} differs from this move's "
                       f"identity {entry.get('identity')} (mid-chain content replacement)")
            continue
        if not check_identity:
            continue
        if any(True for _ in _moves_under(report, target)):
            report.add("unevaluated", "relocation_identity_unverifiable", where,
                       f"part of {target} was moved again, so the directory identity cannot be compared (direct proof needed)")
            continue
        end, _, end_problem = resolve(report, target)
        if end_problem:
            report.add("error", end_problem, where, "chain resolution failed after to")
            continue
        if end is None:
            continue  # retire follows. That the retire entry has the same identity was checked by follower comparison
        current = identity_of(project, end)
        if current is None:
            report.add("error", "relocation_target_missing", where, f"final location {end} does not exist")
        elif current != entry.get("identity"):
            report.add("error", "relocation_identity_mismatch", where,
                       f"identity {current} of final location {end} differs from the recorded {entry.get('identity')} (a content change is not a relocation)")


def check_against_baseline(project: Project, report: LedgerReport, base: Project, label: str) -> set[str]:
    """Compares against the pre-change version (base) (2nd review R2-02). Returns: ids of new entries that could not be verified against the baseline.

    - append-only: each entry of the base ledger must remain in the current ledger with the same id and the same content.
    - A new entry's identity must equal the actual identity of the from path in the base version (the pre-move bytes).
    """
    from .lifecycle import load_layout
    base_path = load_layout(base)["relocation_ledger"]
    base_report = load_ledger(base, base_path)
    if base_report.present and not report.present:
        report.add("error", "relocation_ledger_deleted", base_path,
                   f"the ledger present in {label} is gone. An adopted ledger is not deleted or moved (append-only)")
    if base_report.present and base_path != report.path:
        report.add("error", "relocation_ledger_moved", report.path,
                   f"the ledger location {base_path} of {label} changed. Existing ledgers are not moved")
    current = {str(e.get("id")): e for e in report.entries}
    for entry in base_report.entries:
        eid = str(entry.get("id"))
        if current.get(eid) != entry:
            report.add("error", "relocation_ledger_rewritten", f"{report.path}#{eid}",
                       f"a ledger entry of {label} was changed or disappeared. The ledger is append-only")
    known = {str(e.get("id")) for e in base_report.entries}
    unverifiable: set[str] = set()
    for entry in report.entries:
        eid = str(entry.get("id"))
        if eid in known or entry.get("kind") not in ("move", "retire"):
            continue
        before = identity_of(base, norm_path(str(entry.get("from") or "")))
        if before is None:
            unverifiable.add(eid)
            report.add("unevaluated", "relocation_source_unverifiable", f"{report.path}#{eid}",
                       f"the from path is absent in {label}, so the pre-move identity could not be compared")
        elif before != entry.get("identity"):
            report.add("error", "relocation_source_identity_mismatch", f"{report.path}#{eid}",
                       f"the from identity {before} of {label} differs from the recorded {entry.get('identity')} (not the pre-move bytes)")
    return unverifiable


def baseline_check(project: Project, report: LedgerReport, since: str | None = None) -> None:
    """For a working tree project, compares against the ledger and from bytes of HEAD (and since). Shared by health, relocations, and evidence."""
    if not isinstance(project.source, FsSource):
        return
    root = project.source.root
    checked = 0
    for rev in ["HEAD"] + ([since] if since else []):
        ok = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", rev], capture_output=True)
        if ok.returncode != 0:
            continue
        from .project import open_project
        base, _ = open_project(GitSource(root, rev), dict(project.contracts))
        check_against_baseline(project, report, base, rev)
        checked += 1
    if not checked:
        # 5th review R5-02: with no pre-change version at all, the pre-move identity cannot be proven. Not returned as a normal move.
        for entry in report.entries:
            if entry.get("kind") in ("move", "retire"):
                report.add("unevaluated", "relocation_baseline_unavailable", f"{report.path}#{entry.get('id')}",
                           "no pre-change Git version exists, so the pre-move identity could not be compared")


def valid_moves(report: LedgerReport) -> list[tuple[str, str]]:
    """(from, to) of move entries without defects. Sealed exceptions apply only to these exact pairs."""
    bad = {f["where"].split("#", 1)[-1] for f in report.findings if f["severity"] in ("error", "unevaluated")}
    return [(norm_path(str(e.get("from"))), norm_path(str(e.get("to"))))
            for e in report.entries if e.get("kind") == "move" and isinstance(e.get("to"), str) and str(e.get("id")) not in bad]


def paired(moves: list[tuple[str, str]], old: str, new: str | None) -> bool:
    """Is old → new an exact correspondence of some valid move (if new is None, was old the original location of a valid move)?"""
    for src, dst in moves:
        if covers(src, old):
            target = dst + old[len(src):]
            if new is None or norm_path(new) == target:
                return True
    return False


def resolve_trace(report: LedgerReport, path: str) -> tuple[str | None, list[str], str | None]:
    """Same as resolve but also returns the list of ledger entry ids actually used (4th review R4-03)."""
    current = norm_path(path)
    visited, used = {current}, []
    for _ in range(MAX_CHAIN):
        match = None
        for entry in report.entries:
            src = norm_path(str(entry.get("from") or ""))
            if src and covers(src, current):
                if match is None or len(src) > len(norm_path(str(match.get("from")))):
                    match = entry
        if match is None:
            return current, used, None
        used.append(str(match.get("id")))
        if match.get("kind") == "retire":
            return None, used, None
        target = norm_path(str(match.get("to") or ""))
        if not target:
            return None, used, "relocation_target_missing"
        current = target + current[len(norm_path(str(match.get("from")))):]
        if current in visited:
            return None, used, "relocation_cycle"
        visited.add(current)
    return None, used, "relocation_chain_too_long"


def invalid_ids(report: LedgerReport) -> set[str]:
    return {f["where"].split("#", 1)[-1] for f in report.findings if f["severity"] in ("error", "unevaluated") and "#" in f["where"]}


def resolve(report: LedgerReport, path: str) -> tuple[str | None, int, str | None]:
    """Resolves an old path through the ledger. (final path or None (retire), number of steps, problem code)."""
    current = norm_path(path)
    visited = {current}
    for step in range(1, MAX_CHAIN + 1):
        match = None
        for entry in report.entries:
            src = norm_path(str(entry.get("from") or ""))
            if src and covers(src, current):
                if match is None or len(src) > len(norm_path(str(match.get("from")))):
                    match = entry
        if match is None:
            return (current, step - 1, None) if step > 1 else (current, 0, None)
        if match.get("kind") == "retire":
            return None, step, None
        target = norm_path(str(match.get("to") or ""))
        if not target:
            return None, step, "relocation_target_missing"
        src = norm_path(str(match.get("from")))
        current = target + current[len(src):]
        if current in visited:
            return None, step, "relocation_cycle"
        visited.add(current)
    return None, MAX_CHAIN, "relocation_chain_too_long"
