"""Project health (core.yaml project_health). Report-only; does not modify files.

Grades: error (a confirmed contract violation), warning, info, not_checked. Results are not permission, acceptance, or Human Gate judgments.
Packets of other snapshots are read for structure only, without retro-applying the schema, and their results are warning or below.
"""
from __future__ import annotations

import datetime as _dt
import fnmatch
import re
import subprocess
from pathlib import PurePosixPath
from typing import Any

from . import mdunits
from .lifecycle import (PacketView, classify, copy_places, covers, is_copy, git_rev_tokens, load_layout, load_packets, norm_path,
                        overlaps, sealed_owner, sealed_paths)
from .project import FsSource, GitSource, Project, contract_version
from .relocation import check_against_baseline, exists, load_ledger, paired, resolve, valid_moves, validate

SEVERITIES = ("error", "warning", "info", "not_checked")
MEANING = ("Project health results are deterministic signals against the declared contract. Not permission, acceptance, Human Gate judgments, or semantic accuracy.")
NOT_CHECKED_ALWAYS = [
    "semantic freshness of the index body (prose beyond version markers)",
    "whether adapter sentences semantically expand authority (only structural signals are checked)",
    "substance of grounds for residual resolution",
    "whether verification surfaces actually cover the requirements",
]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
TASK_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")
DEFAULTS = {"raw_evidence_warn_bytes": 20 * 1024 * 1024, "packet_warn_bytes": 64 * 1024, "adapter_warn_bytes": 4096}
CODEX_LIMIT = 32 * 1024
INSTRUCTION_WARN = 24 * 1024


class Health:
    def __init__(self, project: Project, since: str | None = None, today: _dt.date | None = None):
        self.project = project
        self.since = since
        self.today = today or _dt.date.today()
        self.findings: list[dict] = []
        self.not_checked: list[str] = list(NOT_CHECKED_ALWAYS)
        self.layout = load_layout(project)
        self.packets = load_packets(project)
        self.by_id = {p.id: p for p in self.packets if p.id and not p.copy}
        self.sealed = sealed_paths(project, self.packets, self.layout)
        config = project.load(".harness/project.yaml").data
        self.config = config if isinstance(config, dict) else {}
        health = self.config.get("health") if isinstance(self.config.get("health"), dict) else {}
        self.settings = {**DEFAULTS, **{k: v for k, v in health.items() if k in DEFAULTS}}
        self.indexes = [i for i in health.get("indexes") or [] if isinstance(i, dict)]
        self.contract = project.contracts.get(project.content_id)
        self.ledger = load_ledger(project, self.layout["relocation_ledger"], self.contract)
        self._sealed_base = dict(self.sealed)
        self._validated = False

    @staticmethod
    def _propagate(sealed: dict[str, str], ledger, valid: set[str] | None = None) -> dict[str, str]:
        """When a sealed path (or part of it) is moved, the new location of each move step is also sealed (R2-02, R6-02).
        Limited to valid moves, excluding moves into a move's own subtree, and at most MAX_CHAIN rounds (7th review R7-03)."""
        from .relocation import MAX_CHAIN
        if not ledger.present or not ledger.entries:
            return dict(sealed)
        moves = []
        for entry in ledger.entries:
            if entry.get("kind") != "move" or not isinstance(entry.get("to"), str):
                continue
            if valid is not None and str(entry.get("id")) not in valid:
                continue
            src, dst = norm_path(str(entry.get("from") or "")), norm_path(entry["to"])
            if not src or src == dst or covers(src, dst):
                continue
            moves.append((src, dst))
        result = dict(sealed)
        for _ in range(MAX_CHAIN):
            added: dict[str, str] = {}
            for src, dst in moves:
                why = sealed_owner(result, src)
                if why and dst not in result:
                    added.setdefault(dst, f"{why} → moved")
                for root in list(result):
                    if covers(src, root) and root != src:
                        moved = dst + root[len(src):]
                        if moved not in result:
                            added.setdefault(moved, f"{result[root]} → moved")
            if not added:
                break
            result.update(added)
        return result

    def _valid_ids(self) -> set[str]:
        from .relocation import invalid_ids
        bad = invalid_ids(self.ledger)
        return {str(e.get("id")) for e in self.ledger.entries} - bad

    def _ensure_validated(self) -> None:
        """Performs the ledger deterministic validation and pre-change version comparison exactly once. If the current ledger is absent but was in the baseline, that is a violation (R3-01)."""
        if self._validated:
            return
        self._validated = True
        if self.ledger.present and not any(f["severity"] == "error" for f in self.ledger.findings):
            validate(self.project, self.ledger)
        if not any(f["severity"] == "error" and f["code"].startswith("relocation_ledger_") and f["code"] not in
                   ("relocation_ledger_rewritten",) for f in self.ledger.findings):
            from .relocation import baseline_check
            baseline_check(self.project, self.ledger, self.since)
        # Sealed propagation happens after the bounded validation (R7-03). Declared moves seal their destinations regardless of validity:
        # propagation only grows protection, so it is conservative. Waivers (exceptions) use valid moves only (valid_moves, _valid_ids).
        self.sealed = self._propagate(self._sealed_base, self.ledger)

    def add(self, severity: str, check: str, where: str, message: str, **extra: Any) -> None:
        self.findings.append({"severity": severity, "check": check, "where": where, "message": message, **extra})

    # ------------------------------------------------------------------ checks
    def packet_parse(self) -> None:
        copies = [v for v in self.packets if v.copy]
        if copies:
            self.add("info", "packet_copy_in_evidence", "(project)",
                     f"{len(copies)} Packet copies inside evidence locations were excluded from live Packet checks")
        for view in self.packets:
            if view.copy:
                continue
            if view.error:
                self.add("warning", "packet_parse", view.path,
                         f"could not interpret as YAML 1.2, so this Packet's checks are left unevaluated (historical Packets are not rewritten): {view.error[:160]}")
            elif view.size > self.settings["packet_warn_bytes"]:
                self.add("info", "packet_size", view.path, f"Packet {view.size} bytes (threshold {self.settings['packet_warn_bytes']}). A retrieval cost signal")
            if view.data and view.finished_not_closed:
                self.add("info", "accepted_not_closed", view.path,
                         "a Packet left at ACCEPTED with a receipt at the close node. Not treated as active; sealing verdicts follow CLOSED and layout.sealed")

    def _resolve_link(self, index_path: str, target: str) -> str | None:
        target = target.split("#", 1)[0]
        if not target or "://" in target or target.startswith("mailto:"):
            return None
        joined = PurePosixPath(index_path).parent / target
        parts: list[str] = []
        for part in joined.parts:
            if part == "..":
                if parts:
                    parts.pop()
            elif part != ".":
                parts.append(part)
        return "/".join(parts)

    def _exists_or_relocated(self, path: str) -> tuple[bool, str | None]:
        if exists(self.project, path):
            return True, None
        if self.ledger.present:
            final, steps, problem = resolve(self.ledger, path)
            if steps and not problem:
                if final is None:
                    return True, "retired"
                if exists(self.project, final):
                    return True, final
        return False, None

    def index(self) -> None:
        if not self.indexes:
            self.not_checked.append("index checks: project.yaml health.indexes not declared")
            return
        for entry in self.indexes:
            path = entry.get("path")
            text = self.project.source.read(path) if isinstance(path, str) else None
            if text is None:
                self.add("warning", "index_target_missing", str(path), "failed to read a declared index file")
                continue
            lines = text.splitlines()
            for section in entry.get("current_sections") or []:
                span, error = mdunits.resolve_section(lines, section)
                if span is None:
                    self.add("warning", "index_section_unresolved", f"{path}#{section}", str(error))
                    continue
                for line in lines[span[0]:span[1]]:
                    for link in LINK.findall(line):
                        target = self._resolve_link(path, link)
                        if not target:
                            continue
                        view = next((p for p in self.packets if norm_path(p.path) == target), None)
                        if view is not None and view.closed:
                            self.add("warning", "index_current_closed_task", f"{path}#{section}",
                                     f"the current section points to CLOSED Task {view.id} (policies.closeout_freshness)", task=view.id)
            marker = entry.get("version_marker")
            for section in entry.get("canonical_sections") or []:
                span, error = mdunits.resolve_section(lines, section)
                if span is None:
                    self.add("warning", "index_section_unresolved", f"{path}#{section}", str(error))
                    continue
                for line in lines[span[0]:span[1]]:
                    for link in LINK.findall(line):
                        target = self._resolve_link(path, link)
                        if not target:
                            continue
                        cls = classify(target, self.layout, self.packets, self.project.task_root)
                        if cls == "historical":
                            self.add("warning", "index_canonical_historical", f"{path}#{section}", f"the canonical section points to historical {target}")
                        if marker and target.endswith(".md"):
                            body = self.project.source.read(target) or ""
                            found = re.search(marker, "\n".join(body.splitlines()[:15]))
                            label = (found.groupdict().get("v") or found.group(0)) if found else None
                            listed = re.search(marker, line)
                            row_label = (listed.groupdict().get("v") or listed.group(0)) if listed else None
                            if label and row_label and row_label != label:
                                self.add("warning", "index_version_mismatch", f"{path}#{section}",
                                         f"the index row records {target} as {row_label} but the current version is {label}", target=target)
                            elif label and not row_label:
                                self.add("info", "index_version_not_listed", f"{path}#{section}",
                                         f"the index row has no version marker for {target} (currently {label}). Freshness cannot be compared deterministically", target=target)
            for link in LINK.findall(text):
                target = self._resolve_link(path, link)
                if target and not self._exists_or_relocated(target)[0]:
                    self.add("warning", "index_target_missing", path, f"index link target is missing: {target}")

    def references(self) -> None:
        external = 0
        for view in self.packets:
            if not view.data or view.copy:
                continue
            for item in view.artifacts():
                path = item.get("path")
                if not isinstance(path, str) or not path:
                    continue
                if re.match(r"^[a-z][a-z0-9+.-]*:", path):
                    external += 1  # external locators like figma: are not repository paths
                    continue
                ok, moved = self._exists_or_relocated(norm_path(path))
                if ok:
                    if moved:
                        self.add("info", "artifact_reference_relocated", f"{view.path}/artifacts/{item.get('id')}",
                                 f"{path} → {moved} (ledger resolution)")
                    continue
                historical = any(self._git_has(rev, path) for rev in git_rev_tokens(item.get("revision")))
                if historical:
                    continue  # retrieved from the recorded revision
                severity = "error" if view.is_v3 and not view.closed else "warning"
                self.add(severity, "artifact_reference_unresolved", f"{view.path}/artifacts/{item.get('id')}",
                         f"{path} resolves in neither the current tree, the relocation ledger, nor the recorded revision", task=view.id)
        if external:
            self.add("info", "artifact_reference_external", "(project)", f"{external} locators outside the repository were not resolved")

    def _git_has(self, rev: str, path: str) -> bool:
        repo = self._repo()
        if repo is None:
            return False
        return subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{rev}:{path}"], capture_output=True).returncode == 0

    def _repo(self) -> str | None:
        source = self.project.source
        if isinstance(source, FsSource):
            return str(source.root)
        if isinstance(source, GitSource):
            return str(source.repo)
        return None

    def relocations(self) -> None:
        self._ensure_validated()
        if not self.ledger.present and not self.ledger.findings:
            self.not_checked.append(f"relocation checks: no ledger {self.layout['relocation_ledger']} (opt-in, also absent in pre-change versions)")
            return
        self._sealed_retire()
        self._packet_relocation()
        for item in self.ledger.findings:
            if item["severity"] == "unevaluated":
                # 6th review R6-02: relocations that could not be proven are not reported as clean
                self.not_checked.append(f"relocation identity unevaluated: {item['where']}")
                self.add("warning", "relocation_integrity", item["where"], f"{item['code']}: {item['message']}", code=item["code"])
            else:
                self.add(item["severity"], "relocation_integrity", item["where"], f"{item['code']}: {item['message']}", code=item["code"])

    def _packet_relocation(self) -> None:
        """Task Packets are not relocated (ADR-1 class table, 8th review R8-03). Moving them loses the inventory and sealing.
        A Task Packet is identified by content (`kind: task`, excluding evidence copies), not by extension (9th review R9-04).
        Looks at Packet paths of the current tree and HEAD, all of task_root, and task documents inside Git blobs/trees pointed to by ledger identities."""
        packet_paths = [norm_path(p.path) for p in self.packets if not p.copy]
        repo = self._repo()
        if isinstance(self.project.source, FsSource) and repo is not None:
            ok = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True)
            if ok.returncode == 0:
                from .project import open_project
                base, _ = open_project(GitSource(self.project.source.root, "HEAD"), dict(self.project.contracts))
                packet_paths += [norm_path(p.path) for p in load_packets(base) if not p.copy]
        task_root = norm_path(self.project.task_root)
        declared, configured = copy_places(self.project, self.packets)
        live_ids = {p.id for p in self.packets if p.data is not None and p.id and not p.copy}

        def live_location(path: str, pid: str | None) -> bool:  # a live Task Packet location: inside task_root and not a copy
            # The move source itself is absent from the current tree, so the same id in live_ids is a live Packet at another path (12th review R12-04)
            return covers(task_root, path) and not is_copy(path, pid, task_root, declared, configured, live_ids)
        for entry in self.ledger.entries:
            src = norm_path(str(entry.get("from") or ""))
            if not src:
                continue
            hit = next((p for p in packet_paths if covers(src, p)), None)
            if hit is None and covers(src, task_root):
                hit = task_root
            if hit is None and repo is not None:  # a Packet already moved, absent from current tree and HEAD: the task document at the live location of the original bytes
                hit = self._identity_holds_packet(repo, str(entry.get("identity") or ""), src, live_location)
            if hit:
                self.ledger.add("error", "relocation_task_packet", f"{self.ledger.path}#{entry.get('id')}",
                                f"the Task Packet ({hit}) is not relocated or retired. Historical Packets remain under task_root")

    @staticmethod
    def _identity_holds_packet(repo: str, identity: str, src: str, live_location) -> str | None:
        """Task document paths, among the original bytes of ledger identities (git-blob, git-tree), that are at live Packet locations (inside task_root, outside copy locations).
        Packet snapshots inside documents and evidence are copies and may be moved (10th review R10-04)."""
        from . import yamlio
        kind, _, oid = identity.partition(":")
        if kind == "git-blob":
            blobs = [(oid, src)]
        elif kind == "git-tree":
            listed = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "-z", oid], capture_output=True)
            blobs = []
            for row in listed.stdout.split(b"\0"):
                meta, _, name = row.partition(b"\t")
                parts = meta.split()
                if len(parts) == 3 and parts[1] == b"blob":
                    blobs.append((parts[2].decode(), f"{src}/{name.decode('utf-8', 'replace')}"))
        else:
            return None
        for oid, path in blobs:
            if not path.endswith((".yaml", ".yml")):
                continue
            shown = subprocess.run(["git", "-C", repo, "cat-file", "-p", oid], capture_output=True)
            if shown.returncode != 0:
                continue
            data, error = yamlio.load(shown.stdout.decode("utf-8", "replace"))
            if error is None and isinstance(data, dict) and data.get("kind") == "task" and isinstance(data.get("workflow"), dict) \
                    and live_location(path, data.get("id") if isinstance(data.get("id"), str) else None):
                return path
        return None

    def _sealed_retire(self) -> None:
        """Sealed records (including moved locations) cannot be retired (core artifact_lifecycle.relocation.retire, 6th review R6-02)."""
        if getattr(self, "_retire_checked", False):
            return
        self._retire_checked = True
        sealed = self._propagate(self._sealed_base, self.ledger)
        head = self._sealed_at("HEAD") if isinstance(self.project.source, FsSource) and self._repo() is not None else None
        if head:
            sealed.update(self._propagate(head, self.ledger))
        for entry in self.ledger.entries:
            if entry.get("kind") != "retire":
                continue
            src = norm_path(str(entry.get("from") or ""))
            why = sealed_owner(sealed, src) or next((w for r, w in sealed.items() if covers(src, r)), None)
            if why:
                self.ledger.add("error", "sealed_retired", f"{self.ledger.path}#{entry.get('id')}",
                                f"the sealed record ({why}) cannot be retired. Compaction and cleanup are not deletion either")

    def sealed_scope(self) -> None:
        self._ensure_validated()
        # The exception covers only writes inside the from and to paths this Task's ledger moves recorded (R3). Entire parent directories are not waived.
        moves: dict[str, list[str]] = {}
        for e in self.ledger.entries:
            if e.get("kind") == "move":
                moves.setdefault(str(e.get("task")), []).extend(
                    norm_path(str(p)) for p in (e.get("from"), e.get("to")) if isinstance(p, str))
        for view in self.packets:
            if not view.active:
                continue
            exempt_roots = moves.get(view.id, [])
            for write in view.scope_write():
                hits = [(root, why) for root, why in self.sealed.items() if root != norm_path(view.path) and overlaps(write, root)]
                if not hits:
                    continue
                if any(covers(root, write) for root in exempt_roots):
                    self.add("info", "sealed_relocation_scope", f"{view.path}/scope/write",
                             f"{write} overlaps a sealed path but is inside this Task's ledger move from and to")
                    continue
                severity = "error" if view.is_v3 else "warning"
                sample = ", ".join(f"{r}({w})" for r, w in hits[:3])
                self.add(severity, "sealed_write_scope", f"{view.path}/scope/write",
                         f"the write scope {write} of active Task {view.id} overlaps {len(hits)} sealed paths: {sample}",
                         task=view.id, overlaps=len(hits))

    def _status(self) -> list[tuple[str, str, str | None]]:
        """Working tree changes (code, path, original path). Includes untracked files."""
        out = subprocess.run(["git", "-C", self._repo(), "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                             capture_output=True)
        items = [p.decode() for p in out.stdout.split(b"\0")]
        result, index = [], 0
        while index < len(items):
            entry = items[index]
            index += 1
            if len(entry) < 4:
                continue
            code, path, orig = entry[:2].strip(), entry[3:], None
            if code.startswith("R") or code.startswith("C"):
                orig = items[index] if index < len(items) else None
                index += 1
            result.append((code, path, orig))
        return result

    def _diff(self, rev: str) -> list[tuple[str, str, str | None]]:
        out = subprocess.run(["git", "-C", self._repo(), "-c", "core.quotepath=off", "diff", "--name-status", "-z", "-M", rev, "HEAD"],
                             capture_output=True)
        items = [p.decode() for p in out.stdout.split(b"\0")]
        result, index = [], 0
        while index < len(items):
            code = items[index]
            index += 1
            if not code:
                continue
            if code.startswith(("R", "C")):
                orig, path = items[index], items[index + 1]
                index += 2
            else:
                path, orig = items[index], None
                index += 1
            result.append((code, path, orig))
        return result

    def _sealed_at(self, rev: str) -> dict[str, str] | None:
        from .project import open_project
        try:
            base_project, _ = open_project(GitSource(self.project.source.root, rev), dict(self.project.contracts))
            base_layout = load_layout(base_project)
            sealed = sealed_paths(base_project, load_packets(base_project), base_layout)
            return self._propagate(sealed, load_ledger(base_project, base_layout["relocation_ledger"]))
        except Exception as error:  # pragma: no cover - diagnostic
            self.add("info", "sealed_baseline_unavailable", rev, str(error))
            return None

    def sealed_modified(self) -> None:
        """Modification or deletion of sealed bytes and new output in sealed namespaces (R2). The baseline is the sealed set of pre-change versions (HEAD, --since).
        Returning a Packet to OPEN in the working tree, or deleting the manifest, does not lift sealing."""
        if not isinstance(self.project.source, FsSource) or self._repo() is None:
            self.not_checked.append("sealed modification checks: not a Git working tree, so no comparison")
            return
        head = subprocess.run(["git", "-C", self._repo(), "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True)
        if head.returncode != 0:
            self.not_checked.append("sealed modification checks: no HEAD commit")
            return
        self._ensure_validated()
        moves = valid_moves(self.ledger)  # only exact from→to pairs of defect-free moves are exceptions
        checks = []
        base_head = self._sealed_at("HEAD")
        if base_head is not None:
            checks.append(("working tree", base_head, self._status()))
        if self.since:
            base_since = self._sealed_at(self.since)
            if base_since is not None:
                checks.append((f"{self.since}..HEAD", base_since, self._diff(self.since)))
        for label, baseline, changes in checks:
            for code, path, orig in changes:
                new = norm_path(path)
                old = norm_path(orig) if orig else None
                if code.startswith(("R", "C")) and old:
                    old_sealed, new_sealed = sealed_owner(baseline, old), sealed_owner(baseline, new)
                    if (old_sealed or new_sealed) and not paired(moves, old, new):
                        target = old if old_sealed else new
                        check = "sealed_modified" if old_sealed else "sealed_namespace_added"
                        self.add("error", check, target, f"{label}: the move {old} → {new} is not an exact correspondence of a valid ledger move")
                    continue
                why = sealed_owner(baseline, new)
                if not why:
                    continue
                if code in ("A", "??"):
                    sources = [src + new[len(dst):] for src, dst in moves if covers(dst, new)]
                    if not any(sealed_owner(baseline, s) for s in sources):
                        self.add("error", "sealed_namespace_added", new,
                                 f"{label}: a new file appeared in a sealed namespace ({why}). New output goes to the current Task namespace")
                    continue
                if code.startswith("D") and paired(moves, new, None):
                    continue  # the original location of a valid move. The new location's existence and bytes are checked by the relocation checks
                self.add("error", "sealed_modified", new, f"{label}: the sealed path ({why}) changed (status {code}). Corrections are appended as new records")

    def residuals(self) -> None:
        raw_dispositions: list[tuple[str, dict]] = []
        refs: set[str] = set()
        raw_inherited: list[tuple[str, str]] = []
        for view in self.packets:
            if not view.data or view.copy:
                continue
            delivery = view.data.get("delivery") or {}
            for d in delivery.get("residual_dispositions") or []:
                if isinstance(d, dict) and isinstance(d.get("ref"), str):
                    raw_dispositions.append((view.id, d))
            for index, r in enumerate(delivery.get("residual_risks") or []):
                if isinstance(r, dict):
                    refs.add(f"{view.id}#{r.get('id') or index}")
                    if isinstance(r.get("inherited_from"), str):
                        raw_inherited.append((f"{view.id}#{r.get('id') or index}", r["inherited_from"]))
        # A disposition closes the original residual only when its links resolve deterministically (R4, R2-03). If unresolved, the original risk stays open.
        dispositions: dict[str, list[str]] = {}
        successors: dict[str, set[str]] = {}
        terminal: set[str] = set()
        for owner, d in raw_dispositions:
            ref, status, target = d["ref"], d.get("status"), d.get("to")
            label = f"{owner}:{status}"
            if ref not in refs:
                self.add("warning", "residual_disposition_dangling", ref, f"the disposition ({label}) points to a nonexistent residual")
                continue
            if status in ("transferred", "superseded"):
                if not isinstance(target, str) or target not in refs or target == ref:
                    self.add("warning", "residual_disposition_dangling_target", ref,
                             f"the to {target!r} of {label} is not another existing residual. The original residual stays open")
                    continue
            dispositions.setdefault(ref, []).append(label)
            if status in ("transferred", "superseded"):
                successors.setdefault(ref, set()).add(target)
            else:
                terminal.add(ref)
        for ref, by in dispositions.items():
            if len(by) > 1:
                self.add("warning", "residual_disposition_duplicate", ref, f"multiple dispositions: {', '.join(by)}")
        inherited: set[str] = set()
        for child, parent in raw_inherited:
            if parent not in refs or parent == child:
                self.add("warning", "residual_inherited_dangling", child, f"inherited_from {parent} is not another existing residual")
                continue
            inherited.add(parent)
            successors.setdefault(parent, set()).add(child)
        from .lifecycle import residual_closure
        closed_refs, cyclic = residual_closure(refs, terminal, successors)
        # Successor residuals inheriting another residual's risk. owner and due are checked even while the carrying Packet is in progress (13th review R13-02)
        carriers = {target for targets in successors.values() for target in targets}
        for ref in sorted(cyclic):
            self.add("warning", "residual_transfer_cycle", ref,
                     "transfer and inheritance links cycle, so no residual actually inherited the risk. The original residual stays open")
        legacy_unresolvable = 0
        for view in self.packets:
            if not view.data or view.copy:
                continue
            residuals = (view.data.get("delivery") or {}).get("residual_risks") or []
            for index, r in enumerate(residuals):
                where = f"{view.path}/delivery/residual_risks/{index}"
                if not isinstance(r, dict):
                    if view.is_v3 and view.closed:
                        self.add("error", "residual_ownerless", where, "closed with a residual lacking owner structure", task=view.id)
                    continue
                ref = f"{view.id}#{r.get('id') or index}"
                if ref in closed_refs or (not view.closed and ref not in carriers):
                    continue  # already disposed, or its own residual whose owning Task is still in progress
                kind, owner_ref = r.get("owner_kind"), r.get("owner_ref")
                if isinstance(r.get("due"), str):
                    try:
                        if _dt.date.fromisoformat(r["due"]) < self.today:
                            self.add("warning", "residual_condition_elapsed", where, f"due {r['due']} has passed without a disposition record", ref=ref)
                    except ValueError:
                        pass
                if owner_ref:
                    if kind in ("task", None) and owner_ref in self.by_id:
                        target = self.by_id[owner_ref]
                        if target.closed:
                            self.add("warning", "residual_owner_closed", where,
                                     f"the owner {owner_ref} of an open residual is CLOSED{' (itself)' if owner_ref == view.id else ''}", ref=ref)
                    elif kind == "task":
                        self.add("warning", "residual_owner_missing", where, f"owner Task {owner_ref} does not exist", ref=ref)
                    continue
                owner = str(r.get("owner") or "")
                ids = [t for t in TASK_ID.findall(owner) if t in self.by_id]
                if not ids:
                    if view.is_v3:
                        self.add("info", "residual_owner_unresolvable", where, f"no owner_ref, so the owner cannot be resolved: {owner[:60]}", ref=ref)
                    else:
                        legacy_unresolvable += 1
                    continue
                live = [t for t in ids if not self.by_id[t].closed]
                if not live:
                    self.add("warning", "residual_owner_closed", where,
                             f"all Tasks {', '.join(ids)} pointed to by an open residual's owner are CLOSED"
                             f"{' (including itself)' if view.id in ids else ''}{'' if view.is_v3 else ' [earlier snapshot: string resolution]'}",
                             ref=ref, legacy=not view.is_v3)
        if legacy_unresolvable:
            self.add("info", "residual_owner_unresolvable", "(earlier snapshot)",
                     f"{legacy_unresolvable} open residual(s) whose free-string owner cannot resolve to a Task (not retro-enforced)")

    def evidence_growth(self) -> None:
        from .evidence import _resolver, task_evidence
        find = _resolver(self.project, self.layout)
        limit = self.settings["raw_evidence_warn_bytes"]
        total = {"authoritative": 0, "supporting": 0, "raw": 0}
        for view in self.packets:
            if not view.data or view.copy:
                continue
            row = task_evidence(self.project, view, self.layout, find)
            for tier in total:
                total[tier] += row["tiers"][tier]["bytes"]
            raw = row["tiers"]["raw"]["bytes"]
            if raw > limit:
                self.add("warning", "raw_evidence_growth", view.path, f"raw evidence {raw} bytes (threshold {limit})", task=view.id)
        self.add("info", "evidence_bytes", "(project)", f"bytes per tier: {total}")
        current = list(self.layout["canonical"] or []) + list(self.layout["operational"] or [])
        if not self.layout.declared or not current:
            self.not_checked.append("raw evidence checks in current docs: layout.canonical/operational not declared")
            return
        counts: dict[str, list[int]] = {}
        for root in current:
            for path in self.project.source.list(root) or []:
                if self.layout.is_raw(path):
                    top = "/".join(path.split("/")[:2])
                    counts.setdefault(top, []).append(len(self.project.source.read_bytes(path) or b""))
        for top, sizes in sorted(counts.items()):
            self.add("warning", "raw_evidence_in_current_docs", top, f"{len(sizes)} raw evidence file(s), {sum(sizes)} bytes, in the current docs area")

    def concurrency(self) -> None:
        active = [p for p in self.packets if p.active and not p.blocked]
        for i, a in enumerate(active):
            for b in active[i + 1:]:
                shared = sorted({x for x in a.scope_write() for y in b.scope_write() if overlaps(x, y)})
                shared = [s for s in shared if s not in (".harness/project.yaml",)]
                if shared:
                    self.add("warning", "concurrent_write_scope", f"{a.id} ↔ {b.id}", f"active Task write scopes overlap: {shared[:5]}")

    def registry(self) -> None:
        path = self.layout["verification_registry"]
        if not path:
            self.not_checked.append("verification surface registry: layout.verification_registry not declared")
            return
        doc = self.project.load(path)
        if doc.text is None:
            self.add("error", "verification_registry_invalid", path, "the declared registry file does not exist")
            return
        if doc.error or not isinstance(doc.data, dict) or doc.data.get("kind") != "verification_registry":
            self.add("error", "verification_registry_invalid", path, str(doc.error or "not kind verification_registry"))
            return
        if self.contract is not None and "verification_registry" in (self.contract.get("schemas", {}).get("document", {}).get("definitions", {})):
            from . import schema as _schema
            errors = _schema.validate_definition(self.contract, "verification_registry", doc.data)
            for error in errors:
                self.add("error", "verification_registry_invalid", f"{path}{error.path}", error.message)
            if errors:
                return
        registered: set[str] = set()
        for surface in doc.data.get("surfaces") or []:
            for p in surface.get("paths") or []:
                registered.add(norm_path(p))
                if not exists(self.project, p):
                    self.add("error", "verification_surface_missing", f"{path}#{surface.get('id')}", f"a surface configuration path {p} does not exist")
        excluded = {norm_path(e.get("path")) for e in doc.data.get("exclusions") or [] if isinstance(e, dict)}
        files = self._all_files()
        for pattern in doc.data.get("discovery") or []:
            for f in files:
                if fnmatch.fnmatch(f, pattern) and f not in registered and f not in excluded:
                    self.add("warning", "verification_surface_unregistered", f, f"found by the discovery pattern {pattern} but listed in neither registered nor excluded")

    def _all_files(self) -> list[str]:
        repo = self._repo()
        if repo is None:
            return []
        if isinstance(self.project.source, GitSource):
            out = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "-z", "--name-only", self.project.source.rev], capture_output=True)
        else:
            out = subprocess.run(["git", "-C", repo, "ls-files", "-z", "-co", "--exclude-standard"], capture_output=True)
        return [p.decode() for p in out.stdout.split(b"\0") if p]

    def coverage_owners(self) -> None:
        for view in self.packets:
            if not view.data or view.copy:
                continue
            ref = (view.data.get("plan") or {}).get("coverage_matrix") if isinstance(view.data.get("plan"), dict) else None
            entry = view.manifest().get(ref) if isinstance(ref, str) else None
            if not entry or not isinstance(entry.get("path"), str):
                continue
            matrix = self.project.load(entry["path"]).data
            if not isinstance(matrix, dict):
                continue
            for row in matrix.get("obligations") or []:
                if not isinstance(row, dict) or row.get("disposition") != "owned":
                    continue
                crit = [str(c).split("#", 1)[0] for c in row.get("owner_criterion") or []]
                for task in row.get("owner_task") or []:
                    child = self.by_id.get(task)
                    if child is not None and child.closed and task not in crit:
                        self.add("warning", "coverage_owner_closed_unrefined", f"{entry['path']}#{row.get('local_id')}",
                                 f"the owner child {task} is CLOSED but has no owner_criterion")

    def adapters(self) -> None:
        src = self.project.source
        agents = src.read("AGENTS.md")
        claude = src.read("CLAUDE.md")
        if agents is None:
            self.add("warning", "adapter_import_missing", "AGENTS.md", "the common contract AGENTS.md is missing")
        else:
            size = len(agents.encode())
            if size > CODEX_LIMIT:
                self.add("error", "instruction_size_limit", "AGENTS.md", f"{size} bytes > the Codex default of 32 KiB. Common rules toward the end are dropped in Codex")
            elif size > INSTRUCTION_WARN:
                self.add("warning", "instruction_size_limit", "AGENTS.md", f"{size} bytes. Approaching the Codex default limit of 32 KiB")
        if claude is not None and agents is not None:
            lines = [l.strip() for l in claude.splitlines()]
            if "@AGENTS.md" not in lines:
                self.add("error", "adapter_import_missing", "CLAUDE.md",
                         "CLAUDE.md does not import @AGENTS.md. When CLAUDE.md exists, Claude Code does not read AGENTS.md directly")
        adapter_texts = {"CLAUDE.md": claude} if claude is not None else {}
        for path in src.list(".harness/adapters") or []:
            if path.endswith(".md"):
                adapter_texts[path] = src.read(path)
        common = set()
        if agents:
            common = {self._norm(p) for p in re.split(r"\n\s*\n", agents) if len(self._norm(p)) >= 60}
        for path, text in adapter_texts.items():
            if not text:
                continue
            body = "\n".join(l for l in text.splitlines() if not l.strip().startswith("@"))
            limit = self.settings["adapter_warn_bytes"] if path == "CLAUDE.md" else 2 * self.settings["adapter_warn_bytes"]
            if len(body.encode()) > limit:
                self.add("warning", "adapter_size", path, f"{len(body.encode())} bytes of body outside imports (threshold {limit}). Check whether common rules are duplicated")
            for para in re.split(r"\n\s*\n", text):
                for line in para.splitlines():
                    n = self._norm(line)
                    if len(n) >= 60 and any(n in c for c in common):
                        self.add("warning", "adapter_duplicates_common_contract", path, f"a common contract sentence is duplicated: «{n[:50]}»")
                        break
        for path in self._all_files():
            name = path.rsplit("/", 1)[-1]
            if name == "AGENTS.override.md":
                self.add("warning", "instruction_override_present", path, "an override only Codex reads. Its meaning can diverge from Claude Code")
            elif name in ("AGENTS.md", "CLAUDE.md") and "/" in path and not path.startswith(("node_modules/", "dist/")):
                self.add("info", "nested_instruction", path, "subdirectory instructions load at different times per runtime (Codex: path linked at startup; Claude: when a file in that directory is read)")
            elif name == "CLAUDE.local.md" or path.startswith(".claude/rules/"):
                self.add("info", "runtime_only_instruction", path, "a Claude-only instruction location. Do not put Cairn common rules there")

    @staticmethod
    def _norm(text: str) -> str:
        return mdunits.normalize(re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", text))

    def project_config(self) -> None:
        raw = self.project.source.read_bytes(".harness/project.yaml") or b""
        text = raw.decode("utf-8", "replace")
        mentioned = sorted({t for t in TASK_ID.findall(text) if t in self.by_id})
        if len(mentioned) >= 3 or len(raw) > 4096:
            self.add("info", "project_config_task_log", ".harness/project.yaml",
                     f"{len(raw)} bytes, mentions {len(mentioned)} Task ID(s). Per-task delegation belongs in Packet scope.authorization")
        if not self.layout.declared:
            self.not_checked.append("layout not declared: class determination uses only defaults (evidence_root etc.) and Task records")
        task_root = norm_path(self.project.task_root)
        for place in self.layout["sealed"] or []:
            if place and covers(norm_path(place), task_root):
                self.add("error", "layout_sealed_covers_task_root", ".harness/project.yaml",
                         f"layout.sealed {place} covers task_root. In-progress Packets get sealed and the Task Packet class cannot change")

    # ------------------------------------------------------------------ run
    def run(self, residuals_only: bool = False) -> dict:
        steps = [self.residuals] if residuals_only else [
            self.packet_parse, self.index, self.references, self.relocations, self.sealed_scope,
            self.sealed_modified, self.residuals, self.evidence_growth, self.concurrency, self.registry,
            self.coverage_owners, self.adapters, self.project_config]
        for step in steps:
            step()
        counts = {s: sum(1 for f in self.findings if f["severity"] == s) for s in SEVERITIES[:3]}
        status = "error" if counts["error"] else ("warning" if counts["warning"] else "clean")
        return {"status": status, "counts": counts, "findings": self.findings,
                "not_checked": sorted(set(self.not_checked)), "meaning": MEANING,
                "packets": len(self.packets), "sealed_paths": len(self.sealed),
                "source": self.project.source.label, "today": self.today.isoformat()}
