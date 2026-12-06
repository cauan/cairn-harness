"""The VS0–VS6 report-only check pipeline (core.yaml validation_contract.companion)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from . import TARGET_CONTRACT, TOOL_NAME, TOOL_VERSION, mdunits, schema, yamlio
from .project import Project, contract_version, text_digests

STAGES = ["VS0", "VS1", "VS2", "VS3", "VS4", "VS5", "VS6"]
STAGE_NAMES = {
    "VS0": "syntax",
    "VS1": "schema_vocabulary",
    "VS2": "packet_artifact_child_links",
    "VS3": "coverage_matrix_integrity",
    "VS4": "source_drift",
    "VS5": "acceptance_deferral_residual_ownership",
    "VS6": "optional_advisory",
}
PASS_MEANING = (
    "Passing means only that the declared contract's deterministic integrity checks passed. It does not mean accuracy,"
    " product acceptance, visual quality, or semantic sufficiency of coverage, and it does not create an acceptance decision."
)
NOT_CHECKED = [
    "sufficiency of scope declarations",
    "appropriateness of decomposition",
    "validity of informative classifications",
    "whether criteria actually imply canonical obligations",
    "sufficiency of observation methods",
    "authenticity of human approval",
    "portability of YAML syntax across parsers (heuristics not implemented)",
    *[f"Markdown enumeration limitations: {item}" for item in mdunits.LIMITATIONS],
]
ACCEPTED_STATES = {"ACCEPTED", "CLOSED"}
BLOCKING = {"defect", "recheck"}
# Verdict and CLI exit codes (N-2). 2 is an invocation or input error like argparse's.
EXIT_CODES = {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 3}
EXIT_USAGE = 2
# info findings meaning that part of the check targets was not evaluated
UNEVALUATED_CODES = {"snapshot_unknown", "contract_hash_unchecked", "no_packets", "orphan_coverage_matrix",
                     "scope_revision_differs", "contract_newer_than_tool"}
VERDICT_MEANING = {
    "PASS": "everything evaluated passed the deterministic checks (see PASS meaning)",
    "FAIL": "one or more deterministic contract defects exist (FAIL even with unevaluated findings)",
    "INCONCLUSIVE": "no defects but unevaluated or re-check targets exist, so no pass is claimed",
}


def _artifact_identity_state(project, path: str, revision) -> str:
    """'missing' | 'mismatch' | 'ok' | 'unverified'. Compares only explicit identities: git-blob and sha256."""
    import hashlib
    import re
    data = project.source.read_bytes(path)
    if data is None:
        listed = project.source.list(path)
        if not listed:
            return "missing"
        return "unverified"
    if isinstance(revision, str):
        found = re.fullmatch(r"git-blob:([0-9a-f]{40})", revision.strip())
        if found:
            return "ok" if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == found.group(1) else "mismatch"
        found = re.fullmatch(r"sha256:([0-9a-f]{64})", revision.strip())
        if found:
            return "ok" if hashlib.sha256(data).hexdigest() == found.group(1) else "mismatch"
    return "unverified"


@dataclass
class Finding:
    stage: str
    severity: str  # defect | recheck | warning | info
    code: str
    where: str
    message: str
    parent: str | None = None
    row: str | None = None


@dataclass
class Options:
    phase: str = "close"  # plan | close
    diagnostic: bool = False  # continue as diagnostic even after an earlier stage fails (no completeness claim)
    packets: list[str] | None = None  # Packet paths to check (all of task_root when absent)
    attach: dict[str, tuple[str, dict]] = field(default_factory=dict)  # past-record diagnosis: parent → (matrix path, contract)
    legacy_as_v4: bool = False  # past-record diagnosis: diagnostically apply candidate.4 ownership rules to earlier-contract Packets too
    stage_a_baseline: dict[str, Any] | None = None  # parent → previous-version matrix data


@dataclass
class Parent:
    id: str
    path: str
    data: dict
    contract: dict | None
    manifest: dict[str, dict] = field(default_factory=dict)
    children: dict[str, dict | None] = field(default_factory=dict)
    matrix_path: str | None = None
    matrix: dict | None = None
    matrix_contract: dict | None = None
    units: dict[str, list[mdunits.Unit]] = field(default_factory=dict)
    row_status: dict[str, str] = field(default_factory=dict)
    pointer_failures: int = 0


class Run:
    def __init__(self, project: Project, options: Options | None = None):
        self.project = project
        self.options = options or Options()
        self.findings: list[Finding] = []
        self.status: dict[str, str] = {}
        self.reasons: dict[str, str] = {}
        self.packets: dict[str, dict] = {}  # id → {path, data, contract}
        self.parents: dict[str, Parent] = {}
        self.inventory: dict[str, Any] = {"record_subkinds": {}, "non_task_yaml": 0}

    # ------------------------------------------------------------------ util
    def add(self, stage: str, severity: str, code: str, where: str, message: str,
            parent: str | None = None, row: str | None = None) -> None:
        self.findings.append(Finding(stage, severity, code, where, message, parent, row))

    def failed(self, stage: str) -> bool:
        return any(f.stage == stage and f.severity == "defect" for f in self.findings)

    def gate(self, stage: str, blocked_by: str | None, reason: str) -> bool:
        """Not evaluated when an earlier stage failed. Continues as diagnostic when diagnostic is set."""
        if blocked_by and (self.failed(blocked_by) or self.status.get(blocked_by) == "not_evaluated"):
            if self.options.diagnostic:
                self.reasons[stage] = f"diagnostic run: {reason} (no completeness claim)"
                return True
            self.status[stage] = "not_evaluated"
            self.reasons[stage] = reason
            return False
        return True

    def packet_contract(self, data: dict) -> dict | None:
        return self.project.contracts.get(data.get("harness_snapshot"))

    # ------------------------------------------------------------------ VS0
    def vs0(self) -> None:
        for core in (".harness/project.yaml", ".harness/core.yaml"):
            doc = self.project.load(core)
            if doc.error and doc.text is not None:
                self.add("VS0", "defect", "yaml_parse", core, doc.error)
        paths = self.options.packets
        if paths is None:
            paths = [p for p in self.project.source.list(self.project.task_root)
                     if p.endswith((".yaml", ".yml"))]
        matrices: list[str] = []
        for path in paths:
            doc = self.project.load(path)
            if doc.text is None:
                self.add("VS0", "defect", "file_missing", path, f"failed to read the file ({doc.error})")
                continue
            if doc.error:
                self.add("VS0", "defect", "yaml_parse", path, doc.error)
                continue
            kind = doc.data.get("kind") if isinstance(doc.data, dict) else None
            if kind == "task" and isinstance(doc.data.get("id"), str) and doc.data["id"]:
                if doc.data["id"] in self.packets:
                    self.add("VS0", "defect", "task_id_duplicate", path,
                             f"id {doc.data['id']!r} overlaps with {self.packets[doc.data['id']]['path']}")
                    continue
                self.packets[doc.data["id"]] = {"path": path, "data": doc.data, "contract": self.packet_contract(doc.data)}
            elif kind == "task":
                self.add("VS0", "defect", "task_id_invalid", path, "kind is task but there is no string id, so it cannot be identified as a Packet")
            elif kind == "coverage_matrix":
                matrices.append(path)
            else:
                self.inventory["non_task_yaml"] += 1
                self.add("VS0", "warning", "unrecognized_yaml", path,
                         f"YAML is neither task nor coverage_matrix (kind {kind!r}), so it was not checked")
        # Decomposition parents and matrix locations (wiring verdicts happen in VS2)
        for pid, packet in self.packets.items():
            data = packet["data"]
            children = (data.get("scope") or {}).get("children") if isinstance(data.get("scope"), dict) else None
            plan = data.get("plan") if isinstance(data.get("plan"), dict) else {}
            if not (children or plan.get("coverage_matrix") or pid in self.options.attach):
                continue
            if packet["contract"] is None and pid not in self.options.attach:
                continue  # different snapshot: reported as unevaluated in VS1; the new contract is not retro-applied
            parent = Parent(pid, packet["path"], data, packet["contract"])
            parent.manifest = {a["id"]: a for a in data.get("artifacts") or []
                               if isinstance(a, dict) and isinstance(a.get("id"), str)}
            self.parents[pid] = parent
        for pid, parent in self.parents.items():
            if pid in self.options.attach:
                path, contract = self.options.attach[pid]
                parent.matrix_path, parent.matrix_contract = path, contract
            else:
                ref = (parent.data.get("plan") or {}).get("coverage_matrix")
                entry = parent.manifest.get(ref) if isinstance(ref, str) else None
                if entry and isinstance(entry.get("path"), str):
                    parent.matrix_path = entry["path"]
                parent.matrix_contract = parent.contract
            if parent.matrix_path:
                doc = self.project.load(parent.matrix_path)
                if doc.text is None:
                    continue  # reported in VS2
                if doc.error:
                    self.add("VS0", "defect", "yaml_parse", parent.matrix_path, doc.error, pid)
                else:
                    parent.matrix = doc.data
        bound = {p.matrix_path for p in self.parents.values()}
        for path in matrices:
            task = self.project.load(path).data.get("task")
            if path not in bound and not (task in self.packets and self.packets[task]["contract"] is None):
                self.add("VS0", "info", "orphan_coverage_matrix", path,
                         f"a matrix not bound to any parent under check (task {task!r}), so it was not checked")
        if not self.packets:
            self.add("VS0", "info", "no_packets", self.project.task_root,
                     "no Task Packet to check found under task_root (nothing to evaluate)")
        self.status["VS0"] = "fail" if self.failed("VS0") else "pass"

    # ------------------------------------------------------------------ VS1
    def vs1(self) -> None:
        if not self.gate("VS1", "VS0", "schema checks not evaluated due to a VS0 failure"):
            return
        core = self.project.load(".harness/core.yaml")
        distribution = self.project.load(".harness/distribution.yaml")
        files = distribution.data.get("files") if isinstance(distribution.data, dict) else None
        core_bytes = self.project.source.read_bytes(".harness/core.yaml")
        if isinstance(files, dict) and ".harness/core.yaml" in files:
            # Compare raw bytes first; if different, check whether the difference is only LF vs CRLF newline notation (N-1).
            recorded = files[".harness/core.yaml"]
            digests = text_digests(core_bytes) if core_bytes is not None else {}
            if core_bytes is None:
                self.add("VS1", "defect", "contract_hash_mismatch", ".harness/core.yaml",
                         "no core.yaml with a recorded hash in distribution.yaml")
            elif recorded != digests["raw"]:
                if recorded in (digests.get("lf"), digests.get("crlf")):
                    self.add("VS1", "info", "contract_line_endings_differ", ".harness/core.yaml",
                             "core.yaml differs from the distribution.yaml record only in newline notation (LF/CRLF) (compared as equivalent)")
                else:
                    self.add("VS1", "defect", "contract_hash_mismatch", ".harness/core.yaml",
                             "the core.yaml hash differs from the distribution.yaml record (mismatch even with newline equivalence; snapshot mismatch)")
        elif core_bytes is not None:
            self.add("VS1", "info", "contract_hash_unchecked", ".harness/distribution.yaml",
                     "distribution.yaml has no core.yaml file hash, so it could not be compared")
        if contract_version(core.data if isinstance(core.data, dict) else None) > TARGET_CONTRACT["contract_version"]:
            self.add("VS1", "info", "contract_newer_than_tool", ".harness/core.yaml",
                     f"contract_version {core.data.get('contract_version')} is newer than the "
                     f"{TARGET_CONTRACT['contract_version']} this tool implements. New rules cannot be checked, so no pass is claimed")
        for pid, packet in self.packets.items():
            data, path, contract = packet["data"], packet["path"], packet["contract"]
            if contract is None:
                self.add("VS1", "info", "snapshot_unknown", path,
                         f"unevaluated because no contract was supplied for harness_snapshot {data.get('harness_snapshot')!r}")
                continue
            for error in schema.validate_definition(contract, "task", data):
                code = "schema"
                if error.path.startswith("/criteria/") and error.code == "additionalProperties":
                    code = "criteria_extra_key"
                elif error.path.startswith("/decisions/"):
                    code = "decision_vocabulary"
                self.add("VS1", "defect", code, f"{path}{error.path}", error.message, pid)
            for artifact in data.get("artifacts") or []:
                if isinstance(artifact, dict) and artifact.get("revision") == "current":
                    self.add("VS1", "warning", "weak_revision", f"{path}/artifacts/{artifact.get('id')}",
                             "a revision of current does not identify a version", pid)
            for decision in data.get("decisions") or []:
                if isinstance(decision, dict) and decision.get("kind") == "record":
                    sub = str(decision.get("subkind"))
                    self.inventory["record_subkinds"][sub] = self.inventory["record_subkinds"].get(sub, 0) + 1
            if "local" in data or ("local" in (data.get("plan") or {})):
                self.add("VS1", "info", "local_extension", path, "local extension record used (not a guard target)", pid)
            if contract_version(contract) >= 3:
                self._v3_packet(pid, path, data)
        for pid, parent in self.parents.items():
            if parent.matrix is None:
                continue
            if parent.matrix_contract is None:
                self.add("VS1", "info", "snapshot_unknown", parent.matrix_path, "unevaluated because the matrix contract was not obtained", pid)
                continue
            for error in schema.validate_definition(parent.matrix_contract, "coverage_matrix", parent.matrix):
                self.add("VS1", "defect", "matrix_schema", f"{parent.matrix_path}{error.path}", error.message, pid)
        self._sidecars(core.data if isinstance(core.data, dict) else None)
        if self.inventory["record_subkinds"]:
            self.add("VS1", "info", "record_subkinds", "decisions",
                     f"record subkind list: {self.inventory['record_subkinds']}")
        self.status["VS1"] = "fail" if self.failed("VS1") else "pass"

    def _sidecars(self, contract: dict | None) -> None:
        """Relocation ledger and verification registry schemas of contract_version 3 projects (R5). Checked when present, skipped when not."""
        if contract_version(contract) < 3:
            return
        config = self.project.load(".harness/project.yaml").data
        layout = (config.get("layout") or {}) if isinstance(config, dict) else {}
        for key, default, name in (("relocation_ledger", ".harness/relocations.yaml", "relocation_ledger"),
                                   ("verification_registry", None, "verification_registry")):
            path = layout.get(key) or default
            if not isinstance(path, str):
                continue
            doc = self.project.load(path)
            if doc.text is None:
                continue
            if doc.error:
                self.add("VS1", "defect", "sidecar_parse", path, doc.error)
                continue
            for error in schema.validate_definition(contract, name, doc.data):
                self.add("VS1", "defect", f"{name}_schema", f"{path}{error.path}", error.message)

    def _v3_packet(self, pid: str, path: str, data: dict) -> None:
        """Additional deterministic rules for contract_version 3 Packets (evidence_manifest, residual ids)."""
        manifest = {a.get("id") for a in data.get("artifacts") or [] if isinstance(a, dict)}
        em = data.get("evidence_manifest")
        if isinstance(em, dict):
            seen: dict[str, str] = {}
            for tier in ("authoritative", "supporting"):
                for ident in em.get(tier) or []:
                    if ident not in manifest:
                        self.add("VS1", "defect", "evidence_manifest_unresolved", f"{path}/evidence_manifest/{tier}",
                                 f"{ident} is not in the artifacts manifest", pid)
                    if ident in seen:
                        self.add("VS1", "defect", "evidence_manifest_tier_overlap", f"{path}/evidence_manifest",
                                 f"{ident} is in both tiers {seen[ident]} and {tier}", pid)
                    seen[ident] = tier
            root = str(em.get("root") or "").rstrip("/")
            for raw in em.get("raw") or []:
                if root and not (raw == root or str(raw).startswith(root + "/")):
                    self.add("VS1", "warning", "evidence_raw_outside_root", f"{path}/evidence_manifest/raw",
                             f"raw {raw} is outside root {root}", pid)
        for index, d in enumerate((data.get("delivery") or {}).get("residual_dispositions") or []):
            if isinstance(d, dict) and d.get("status") in ("transferred", "superseded") and not d.get("to"):
                self.add("VS1", "defect", "residual_disposition_target_missing", f"{path}/delivery/residual_dispositions/{index}",
                         f"the {d.get('status')} disposition requires an inheriting residual (to)", pid)
        recovery = data.get("recovery") or {}
        limit = recovery.get("max_attempts")
        if isinstance(limit, int) and len(recovery.get("attempts") or []) > limit:
            # 7th review R7-02: max_attempts is a finite upper bound on the total number of attempts (packet_semantics.attempts)
            self.add("VS1", "defect", "attempts_exceed_limit", f"{path}/recovery/attempts",
                     f"{len(recovery.get('attempts') or [])} attempts exceed the max_attempts of {limit}", pid)
        ids = [r.get("id") for r in (data.get("delivery") or {}).get("residual_risks") or [] if isinstance(r, dict) and r.get("id")]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            self.add("VS1", "defect", "residual_id_duplicate", f"{path}/delivery/residual_risks", f"duplicate residual id {dup}", pid)

    # ------------------------------------------------------------------ VS2
    def _task_artifact(self, parent: Parent, task_id: str) -> dict | None:
        entry = parent.manifest.get(task_id)
        if not entry or entry.get("kind") != "task" or not isinstance(entry.get("path"), str):
            return None
        doc = self.project.load(entry["path"])
        if doc.error or not isinstance(doc.data, dict) or doc.data.get("kind") != "task":
            return None
        return doc.data

    def vs2(self) -> None:
        if not self.gate("VS2", "VS1", "wiring checks not evaluated due to a VS1 failure"):
            return
        for pid, parent in self.parents.items():
            where = parent.path
            children = (parent.data.get("scope") or {}).get("children") or []
            for child in children:
                resolved = self._task_artifact(parent, child)
                parent.children[child] = resolved
                if resolved is None:
                    self.add("VS2", "defect", "child_unresolved", f"{where}/scope/children/{child}",
                             "child does not resolve to a manifest task artifact with a path", pid)
                else:
                    state = (resolved.get("workflow") or {}).get("state")
                    self.add("VS2", "info", "child_state", child, f"child state {state}", pid)
            requires = contract_version(parent.contract) >= 2 and children and pid not in self.options.attach
            ref = (parent.data.get("plan") or {}).get("coverage_matrix")
            if requires and not ref:
                self.add("VS2", "defect", "coverage_matrix_missing", f"{where}/plan/coverage_matrix",
                         "decomposition Packet has no Coverage Matrix reference", pid)
            if ref and pid not in self.options.attach:
                entry = parent.manifest.get(ref)
                if entry is None:
                    self.add("VS2", "defect", "matrix_unresolved", f"{where}/plan/coverage_matrix",
                             f"{ref} is not in the manifest", pid)
                else:
                    if entry.get("revision") == "current":
                        self.add("VS2", "defect", "matrix_revision_current", f"{where}/artifacts/{ref}",
                                 "a matrix manifest revision cannot be current", pid)
                    if entry.get("kind") != "plan":
                        self.add("VS2", "warning", "matrix_kind", f"{where}/artifacts/{ref}", "a matrix must be kind plan", pid)
            if parent.matrix_path and self.project.load(parent.matrix_path).text is None:
                self.add("VS2", "defect", "matrix_unresolved", parent.matrix_path, "failed to read the matrix file", pid)
            matrix = parent.matrix
            if not isinstance(matrix, dict):
                continue
            if matrix.get("task") != pid:
                self.add("VS2", "defect", "matrix_task_mismatch", parent.matrix_path,
                         f"matrix task {matrix.get('task')!r} ≠ parent {pid}", pid)
            for item in matrix.get("scope") or []:
                artifact = item.get("artifact") if isinstance(item, dict) else None
                if artifact is None:
                    continue
                entry = parent.manifest.get(artifact)
                doc = self.project.load(entry["path"]) if entry and isinstance(entry.get("path"), str) else None
                if doc is None or doc.text is None:
                    detail = f"({doc.error})" if doc is not None else ""
                    self.add("VS2", "defect", "scope_artifact_unresolved", f"{parent.matrix_path}/scope/{artifact}",
                             f"a scope artifact does not resolve to a readable manifest entry{detail}", pid)
            for row in matrix.get("obligations") or []:
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("local_id"))
                failed = 0
                for task in row.get("owner_task") or []:
                    if task not in children:
                        failed += 1
                        self.add("VS2", "defect", "owner_task_not_child", f"{parent.matrix_path}#{rid}",
                                 f"owner_task {task} is not a declared child", pid, rid)
                    elif parent.children.get(task) is None:
                        failed += 1
                        self.add("VS2", "defect", "owner_task_unresolved", f"{parent.matrix_path}#{rid}",
                                 f"the Packet of owner_task {task} does not resolve", pid, rid)
                for entry in row.get("owner_criterion") or []:
                    task = str(entry).split("#", 1)[0]
                    if task not in (row.get("owner_task") or []):
                        failed += 1
                        self.add("VS2", "defect", "owner_criterion_task_mismatch", f"{parent.matrix_path}#{rid}",
                                 f"the Task of {entry} is not in owner_task", pid, rid)
                target = row.get("to")
                if isinstance(target, str):
                    task = target.split("#", 1)[0]
                    if self._task_artifact(parent, task) is None:
                        failed += 1
                        self.add("VS2", "defect", "to_unresolved", f"{parent.matrix_path}#{rid}",
                                 f"to {target} does not resolve", pid, rid)
                if failed:
                    parent.pointer_failures += failed
                    parent.row_status[rid] = "unresolved"
        self._v3_references()
        self.status["VS2"] = "fail" if self.failed("VS2") else "pass"

    def _v3_references(self) -> None:
        """Do the manifest references (packet_semantics.references) of contract_version 3 Packets resolve (3rd review R3-02)?
        plan.artifacts, candidate.artifacts, and evidence.artifact must be artifacts manifest IDs."""
        for pid, packet in self.packets.items():
            if contract_version(packet["contract"]) < 3:
                continue
            data, path = packet["data"], packet["path"]
            ids = {a.get("id") for a in data.get("artifacts") or [] if isinstance(a, dict)}
            refs = [("plan/artifacts", r) for r in (data.get("plan") or {}).get("artifacts") or []]
            candidate = data.get("candidate") if isinstance(data.get("candidate"), dict) else {}
            refs += [("candidate/artifacts", r) for r in candidate.get("artifacts") or []]
            refs += [("verification/evidence", (e or {}).get("artifact")) for e in (data.get("verification") or {}).get("evidence") or []
                     if isinstance(e, dict)]
            for where, ref in refs:
                if ref not in ids:
                    self.add("VS2", "defect", "manifest_reference_unresolved", f"{path}/{where}", f"{ref} is not in the artifacts manifest", pid)
            if ((data.get("workflow") or {}).get("state")) == "CLOSED":
                continue  # closure records may be relocated. Retrievability is checked by health together with the ledger
            manifest = {a.get("id"): a for a in data.get("artifacts") or [] if isinstance(a, dict)}
            for index, ev in enumerate((data.get("verification") or {}).get("evidence") or []):
                if not isinstance(ev, dict) or ev.get("availability") != "available":
                    continue
                entry = manifest.get(ev.get("artifact")) or {}
                target = entry.get("path")
                if not isinstance(target, str):
                    continue
                state = _artifact_identity_state(self.project, target, entry.get("revision"))
                if state == "missing":
                    self.add("VS2", "defect", "evidence_artifact_missing", f"{path}/verification/evidence/{index}",
                             f"the path {target} of available evidence {ev.get('artifact')} cannot be retrieved", pid)
                elif state == "mismatch":
                    self.add("VS2", "defect", "evidence_artifact_revision_mismatch", f"{path}/verification/evidence/{index}",
                             f"the explicit identity of available evidence {ev.get('artifact')} differs from the current bytes", pid)

    # ------------------------------------------------------------------ VS3/VS4
    def _enumerate(self, parent: Parent) -> None:
        by_artifact: dict[str, list[str]] = {}
        for item in parent.matrix.get("scope") or []:
            if not isinstance(item, dict):
                continue
            artifact, sections = item.get("artifact"), item.get("sections") or []
            if artifact is None:
                if sections:
                    self.add("VS3", "defect", "scope_null_with_sections", parent.matrix_path,
                             "a scope item with a null artifact must have empty sections", parent.id)
                continue
            if item.get("revision") is None:
                self.add("VS3", "defect", "scope_revision_missing", f"{parent.matrix_path}/scope/{artifact}",
                         "no scope version", parent.id)
            manifest_rev = (parent.manifest.get(artifact) or {}).get("revision")
            if manifest_rev and item.get("revision") and manifest_rev != item.get("revision"):
                self.add("VS3", "info", "scope_revision_differs", f"{parent.matrix_path}/scope/{artifact}",
                         "the scope version differs from the manifest version (re-enumeration and re-check target)", parent.id)
            by_artifact.setdefault(artifact, []).extend(sections)
        for artifact, sections in by_artifact.items():
            entry = parent.manifest.get(artifact) or {}
            text = self.project.source.read(entry.get("path")) if isinstance(entry.get("path"), str) else None
            if text is None:
                parent.units[artifact] = []
                continue
            units, errors = mdunits.enumerate_sections(artifact, text, sections)
            for error in errors:
                self.add("VS3", "defect", "section_unresolved", f"{parent.matrix_path}/scope/{artifact}", error, parent.id)
            parent.units[artifact] = units

    def _locate(self, parent: Parent, row: dict) -> tuple[str, mdunits.Unit | None]:
        source = row.get("source") or {}
        units = parent.units.get(source.get("artifact"), [])
        found = mdunits.locate(str(source.get("excerpt", "")), units, source.get("hint"))
        if not found:
            return "missing", None
        if len(found) > 1:
            return "ambiguous", None
        unit = found[0]
        return ("ok" if unit.fp == source.get("fingerprint") else "suspect"), unit

    def vs3_vs4(self) -> None:
        run3 = self.gate("VS3", "VS1", "matrix checks not evaluated due to a VS1 failure")
        run4 = self.gate("VS4", "VS1", "drift checks not evaluated due to a VS1 failure")
        if not (run3 or run4):
            return
        pointers_ok = not self.failed("VS2")
        if not pointers_ok and not self.options.diagnostic:
            self.reasons["VS3"] = "Stage B pointer resolution not evaluated due to a VS2 failure"
        for pid, parent in self.parents.items():
            matrix = parent.matrix
            if not isinstance(matrix, dict):
                continue
            self._enumerate(parent)
            rows = [r for r in matrix.get("obligations") or [] if isinstance(r, dict)]
            scope_artifacts = {i.get("artifact") for i in matrix.get("scope") or [] if isinstance(i, dict)}
            seen_ids: set[str] = set()
            covered: dict[tuple[str, int], list[dict]] = {}
            for row in rows:
                rid = str(row.get("local_id"))
                where = f"{parent.matrix_path}#{rid}"
                if rid in seen_ids:
                    self.add("VS3", "defect", "duplicate_local_id", where, "duplicate local_id", pid, rid)
                seen_ids.add(rid)
                source = row.get("source") or {}
                if source.get("artifact") not in scope_artifacts:
                    self.add("VS3", "defect", "row_artifact_out_of_scope", where, "artifact not in scope", pid, rid)
                disposition = row.get("disposition")
                if disposition is None:
                    self.add("VS3", "defect", "unassigned_row", where, "no disposition (unassigned)", pid, rid)
                    parent.row_status[rid] = "unassigned"
                elif disposition == "owned" and not row.get("owner_task"):
                    self.add("VS3", "defect", "owned_without_owner_task", where, "owned without an owner_task", pid, rid)
                elif disposition == "deferred":
                    if not row.get("to"):
                        self.add("VS3", "defect", "deferred_without_target", where, "deferred without a to", pid, rid)
                    elif (str(row["to"]).split("#", 1)[0] not in (parent.data.get("scope") or {}).get("children", [])
                          and not row.get("decision")):
                        self.add("VS3", "defect", "deferred_without_decision", where,
                                 "deferred outside children without a decision", pid, rid)
                    for key in ("reason", "resume_when"):
                        if not row.get(key):
                            self.add("VS3", "defect", f"deferred_without_{key}", where, f"deferred without a {key}", pid, rid)
                elif disposition == "excluded":
                    if not row.get("decision"):
                        self.add("VS3", "defect", "excluded_without_decision", where, "excluded without a decision", pid, rid)
                    if not row.get("reason"):
                        self.add("VS3", "defect", "excluded_without_reason", where, "excluded without a reason", pid, rid)
                status, unit = self._locate(parent, row)
                if run4:
                    if status != "ok":
                        label = {"suspect": "fingerprint mismatch (re-check needed, not a failure verdict)",
                                 "ambiguous": "the excerpt matches several units", "missing": "no matching unit"}[status]
                        self.add("VS4", "recheck", status, where, label, pid, rid)
                        parent.row_status.setdefault(rid, status)
                if unit is not None:
                    covered.setdefault((unit.artifact, unit.line, unit.norm), []).append(row)
                    part = source.get("part")
                    if part and mdunits.normalize(str(part)) not in unit.norm:
                        self.add("VS3", "defect", "part_not_substring", where, "part is not a substring of the unit's normalized text", pid, rid)
                parent.row_status.setdefault(rid, "ok")
            if run3:
                for artifact, units in parent.units.items():
                    for unit in units:
                        shared = covered.get((artifact, unit.line, unit.norm), [])
                        if not shared:
                            self.add("VS3", "defect", "unassigned_unit", f"{parent.matrix_path}/{artifact}",
                                     f"a structural unit with no disposition row: {unit.hint} «{unit.norm[:30]}»", pid)
                        elif len(shared) > 1:
                            parts = [r.get("source", {}).get("part") for r in shared]
                            related = ",".join(sorted(str(r.get("local_id")) for r in shared))
                            if any(p is None for p in parts):
                                self.add("VS3", "defect", "split_without_part", f"{parent.matrix_path}/{artifact}",
                                         f"among several rows of one unit, a row without a part exists: {unit.hint}", pid, related)
                            elif len(set(parts)) != len(parts):
                                self.add("VS3", "defect", "double_disposition", f"{parent.matrix_path}/{artifact}",
                                         f"a double disposition of the same unit and part: {unit.hint}", pid, related)
                if pointers_ok or self.options.diagnostic:
                    self._stage_b(parent, rows)
                self._stage_a_diff(parent, rows)
        if run3:
            self.status["VS3"] = "fail" if self.failed("VS3") else "pass"
        if run4:
            blocking = any(f.stage == "VS4" and f.severity == "recheck" for f in self.findings)
            self.status["VS4"] = "attention" if blocking else "pass"

    def _stage_b(self, parent: Parent, rows: list[dict]) -> None:
        for row in rows:
            if row.get("disposition") != "owned":
                continue
            rid = str(row.get("local_id"))
            where = f"{parent.matrix_path}#{rid}"
            entries = [str(e) for e in row.get("owner_criterion") or []]
            for task in row.get("owner_task") or []:
                child = parent.children.get(task)
                if child is None:
                    continue  # reported in VS2
                criteria = {c.get("id") for c in child.get("criteria") or [] if isinstance(c, dict)}
                mine = [e for e in entries if e.split("#", 1)[0] == task]
                planned = bool((child.get("plan") or {}).get("identity"))
                if planned and not mine:
                    self.add("VS3", "defect", "stage_b_unrefined", where,
                             f"child {task} has no owner_criterion even after its plan (unresolved)", parent.id, rid)
                    parent.row_status[rid] = "unresolved"
                for entry in mine:
                    if entry.split("#", 1)[1] not in criteria:
                        self.add("VS3", "defect", "owner_criterion_dangling", where,
                                 f"{entry} is not a current criterion of the child", parent.id, rid)
                        parent.row_status[rid] = "unresolved"

    def _stage_a_diff(self, parent: Parent, rows: list[dict]) -> None:
        baseline = (self.options.stage_a_baseline or {}).get(parent.id)
        if not isinstance(baseline, dict):
            return
        keys = ("disposition", "owner_task", "to", "reason", "resume_when", "decision")
        before = {str(r.get("local_id")): r for r in baseline.get("obligations") or [] if isinstance(r, dict)}
        after = {str(r.get("local_id")): r for r in rows}
        changed = sorted(rid for rid in set(before) | set(after)
                         if rid not in before or rid not in after
                         or any(before[rid].get(k) != after[rid].get(k) for k in keys))
        if baseline.get("scope") != parent.matrix.get("scope"):
            changed.insert(0, "(scope)")
        if changed:
            self.add("VS3", "info", "stage_a_changed", parent.matrix_path,
                     f"Stage A changes against the previous version (a plan_change record must be checked): {changed[:20]}", parent.id)

    # ------------------------------------------------------------------ VS5
    def _approved_gate(self, parent: Parent, subject: Any) -> bool:
        return any(isinstance(d, dict) and d.get("kind") == "human_gate" and d.get("verdict") == "approved"
                   and d.get("subject") == subject and d.get("role") == "human"
                   and isinstance(d.get("actor"), dict) and d["actor"].get("kind") == "human"
                   for d in parent.data.get("decisions") or [])

    def vs5(self) -> None:
        if self.options.phase != "close":
            self.status["VS5"] = "not_evaluated"
            self.reasons["VS5"] = "phase plan: closure conditions not evaluated"
            return
        if not self.gate("VS5", "VS1", "ownership checks not evaluated due to a VS1 failure"):
            return
        if self.failed("VS2") and not self.options.diagnostic:
            self.status["VS5"] = "not_evaluated"
            self.reasons["VS5"] = "acceptance and deferral pointers not evaluated due to a VS2 failure"
            return
        for pid, parent in self.parents.items():
            matrix = parent.matrix
            children = (parent.data.get("scope") or {}).get("children") or []
            for row in (matrix.get("obligations") or []) if isinstance(matrix, dict) else []:
                if not isinstance(row, dict):
                    continue
                rid, where = str(row.get("local_id")), f"{parent.matrix_path}#{row.get('local_id')}"
                disposition = row.get("disposition")
                if disposition == "owned":
                    entries = [str(e) for e in row.get("owner_criterion") or []]
                    for task in row.get("owner_task") or []:
                        child = parent.children.get(task)
                        if child is None:
                            continue
                        state = (child.get("workflow") or {}).get("state")
                        if state not in ACCEPTED_STATES:
                            self.add("VS5", "defect", "owner_child_not_accepted", where,
                                     f"owner child {task} state {state}", pid, rid)
                        if not any(e.split("#", 1)[0] == task for e in entries):
                            self.add("VS5", "defect", "owner_criterion_missing_at_close", where,
                                     f"{task} cannot be closed without an owner_criterion", pid, rid)
                elif disposition == "deferred" and isinstance(row.get("to"), str) and row.get("decision"):
                    task = row["to"].split("#", 1)[0]
                    if task not in children and not self._approved_gate(parent, row.get("decision")):
                        self.add("VS5", "defect", "deferred_decision_unapproved", where,
                                 f"the decision {row.get('decision')!r} of a deferral outside children ({task}) is not an approved human_gate", pid, rid)
                elif disposition == "excluded" and row.get("decision"):
                    if not self._approved_gate(parent, row.get("decision")):
                        self.add("VS5", "defect", "excluded_decision_unapproved", where,
                                 f"the decision {row.get('decision')!r} is not an approved human_gate", pid, rid)
        for pid, packet in self.packets.items():
            legacy = contract_version(packet["contract"]) < 2
            if legacy and not self.options.legacy_as_v4:
                continue
            data = packet["data"]
            lists = [("delivery/residual_risks", (data.get("delivery") or {}).get("residual_risks")),
                     ("plan/review_brief/residual_risks",
                      ((data.get("plan") or {}).get("review_brief") or {}).get("residual_risks")
                      if isinstance((data.get("plan") or {}).get("review_brief"), dict) else None)]
            for location, items in lists:
                for index, item in enumerate(items or []):
                    ok = isinstance(item, dict) and all(isinstance(item.get(k), str) and item.get(k) for k in ("risk", "owner", "condition"))
                    if not ok:
                        self.add("VS5", "defect", "residual_ownerless", f"{packet['path']}/{location}/{index}",
                                 "a residual risk without owner or follow-up condition structure", pid)
                    elif contract_version(packet["contract"]) >= 3 and location.startswith("delivery") and (
                            item.get("owner_ref") == pid or item.get("owner") == pid):
                        self.add("VS5", "defect", "residual_owner_is_self", f"{packet['path']}/{location}/{index}",
                                 "the closing Task itself cannot be the residual owner", pid)
        self._residual_graph()
        self.status["VS5"] = "fail" if self.failed("VS5") else "pass"

    def _residual_graph(self) -> None:
        """Residual dispositions and inheritance links of v3 Packets resolve to existing residuals and do not cycle (2nd review R2-03)."""
        from .lifecycle import residual_closure
        refs: set[str] = set()
        for pid, packet in self.packets.items():
            for index, r in enumerate((packet["data"].get("delivery") or {}).get("residual_risks") or []):
                if isinstance(r, dict):
                    refs.add(f"{pid}#{r.get('id') or index}")
        successors: dict[str, set[str]] = {}
        terminal: set[str] = set()
        for pid, packet in self.packets.items():
            if contract_version(packet["contract"]) < 3:
                continue
            delivery = packet["data"].get("delivery") or {}
            for index, d in enumerate(delivery.get("residual_dispositions") or []):
                if not isinstance(d, dict):
                    continue
                where = f"{packet['path']}/delivery/residual_dispositions/{index}"
                ref, status, target = d.get("ref"), d.get("status"), d.get("to")
                if ref not in refs:
                    self.add("VS5", "defect", "residual_disposition_unresolved", where, f"ref {ref} is not a residual of a check target", pid)
                    continue
                if status in ("transferred", "superseded"):
                    if target not in refs or target == ref:
                        self.add("VS5", "defect", "residual_disposition_unresolved", where, f"to {target} is not another existing residual", pid)
                        continue
                    successors.setdefault(ref, set()).add(target)
                else:
                    terminal.add(ref)
            for index, r in enumerate(delivery.get("residual_risks") or []):
                parent = r.get("inherited_from") if isinstance(r, dict) else None
                if isinstance(parent, str):
                    child = f"{pid}#{r.get('id') or index}"
                    if parent not in refs or parent == child:
                        self.add("VS5", "defect", "residual_inherited_unresolved", f"{packet['path']}/delivery/residual_risks/{index}",
                                 f"inherited_from {parent} is not another existing residual", pid)
                        continue
                    successors.setdefault(parent, set()).add(child)
        _, cyclic = residual_closure(refs, terminal, successors)
        for ref in sorted(cyclic):
            self.add("VS5", "defect", "residual_transfer_cycle", ref, "residual transfer and inheritance links cycle", ref.split("#", 1)[0])

    # ------------------------------------------------------------------ VS6
    def vs6(self) -> None:
        for pid, parent in self.parents.items():
            counts: dict[str, int] = {}
            for row in (parent.matrix or {}).get("obligations") or [] if isinstance(parent.matrix, dict) else []:
                for entry in (row.get("owner_criterion") or []) if isinstance(row, dict) else []:
                    counts[str(entry)] = counts.get(str(entry), 0) + 1
            for entry, count in sorted(counts.items()):
                if count >= 11:
                    self.add("VS6", "info", "coarse_criterion", entry, f"owns {count} rows (coarse criterion signal)", pid)
        self.status["VS6"] = "pass"

    # ------------------------------------------------------------------ run
    def execute(self) -> dict:
        self.vs0()
        self.vs1()
        self.vs2()
        self.vs3_vs4()
        self.vs5()
        self.vs6()
        return self.report()

    def verdict(self, diagnostic_blocked: bool) -> dict:
        """FAIL (deterministic contract defects) > INCONCLUSIVE (unevaluated, re-check) > PASS. The human-facing summary and exit code use these values."""
        defects = sorted({f"{f.stage} {f.code}" for f in self.findings if f.severity == "defect"})
        pending: list[str] = []
        for stage in STAGES:
            if self.status[stage] == "not_evaluated" and not (stage == "VS5" and self.options.phase == "plan"):
                pending.append(f"{stage} not evaluated: {self.reasons.get(stage) or 'no reason'}")
        for stage in STAGES:
            if self.status[stage] == "attention":
                pending.append(f"{stage} re-check: {sum(1 for f in self.findings if f.stage == stage and f.severity == 'recheck')} item(s)")
        for code in sorted(UNEVALUATED_CODES):
            count = sum(1 for f in self.findings if f.code == code)
            if count:
                pending.append(f"{code}: {count} item(s) (the corresponding targets were not evaluated)")
        if diagnostic_blocked:
            pending.append("diagnostic run: these are results after an earlier stage failed, so no completeness is claimed")
        status = "FAIL" if defects else ("INCONCLUSIVE" if pending else "PASS")
        return {"status": status, "exit_code": EXIT_CODES[status], "meaning": VERDICT_MEANING[status],
                "defects": defects, "unevaluated": pending}

    def report(self) -> dict:
        for stage in STAGES:
            self.status.setdefault(stage, "not_evaluated")
        diagnostic_blocked = any("diagnostic run" in r for r in self.reasons.values())
        complete: dict[str, bool] = {}
        for pid, parent in self.parents.items():
            if parent.matrix is None:
                complete[pid] = False
                continue
            clean = all(self.status[s] == "pass" for s in STAGES[:6])
            mine = any(f.parent == pid and f.severity in BLOCKING and f.stage in STAGES[:6] for f in self.findings)
            complete[pid] = clean and not mine and not diagnostic_blocked and self.options.phase == "close"
        return {
            "verdict": self.verdict(diagnostic_blocked),
            "tool": {"name": TOOL_NAME, "version": TOOL_VERSION, "target_contract": TARGET_CONTRACT},
            "method": "tool",
            "parser": yamlio.PARSER,
            "source": self.project.source.label,
            "contracts": sorted(self.project.contracts),
            "phase": self.options.phase,
            "diagnostic": self.options.diagnostic,
            "stages": {s: {"name": STAGE_NAMES[s], "status": self.status[s], "reason": self.reasons.get(s)} for s in STAGES},
            "findings": [asdict(f) for f in self.findings],
            "rows": {pid: dict(sorted(p.row_status.items())) for pid, p in self.parents.items()},
            "pointer_failures": {pid: p.pointer_failures for pid, p in self.parents.items()},
            "coverage_complete": complete,
            "pass_meaning": PASS_MEANING,
            "not_checked": NOT_CHECKED,
        }
