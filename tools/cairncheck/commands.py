"""Authoring helpers: skeleton generation, child row projection, reviewer seed assembly.

What the tool deterministically produces is only units, provisional local_id, excerpt, fingerprint, and hint.
disposition, owner_task, owner_criterion, and deferral/exclusion grounds are declared by a human or agent.
"""
from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from . import mdunits
from .project import Project


def _artifact_text(project: Project, manifest: dict[str, dict], artifact: str) -> str | None:
    entry = manifest.get(artifact) or {}
    path = entry.get("path")
    return project.source.read(path) if isinstance(path, str) else None


def enumerate_scope(project: Project, manifest: dict[str, dict], scope: list[dict]) -> tuple[list[mdunits.Unit], list[str]]:
    units: list[mdunits.Unit] = []
    errors: list[str] = []
    for item in scope:
        artifact = item.get("artifact")
        if artifact is None:
            continue
        text = _artifact_text(project, manifest, artifact)
        if text is None:
            errors.append(f"{artifact}: failed to read the source text")
            continue
        found, problems = mdunits.enumerate_sections(artifact, text, item.get("sections") or [])
        errors.extend(f"{artifact}: {p}" for p in problems)
        known = {(u.artifact, u.line) for u in units}
        units.extend(u for u in found if (u.artifact, u.line) not in known)
    return units, errors


def skeleton(project: Project, parent: dict, scope: list[dict]) -> tuple[dict, list[str]]:
    """A matrix draft with disposition null rows. Does not fill in dispositions."""
    manifest = {a["id"]: a for a in parent.get("artifacts") or [] if isinstance(a, dict) and "id" in a}
    units, errors = enumerate_scope(project, manifest, scope)
    rows: list[dict[str, Any]] = []
    by_artifact: dict[str, list[mdunits.Unit]] = {}
    for unit in units:
        by_artifact.setdefault(unit.artifact, []).append(unit)
    for artifact, group in by_artifact.items():
        universe = [u.norm for u in group]
        slug = re.sub(r"[^A-Za-z0-9]+", "-", artifact).strip("-").upper() or "DOC"
        for index, unit in enumerate(group, start=1):
            excerpt = mdunits.excerpt_for(unit.norm, universe)
            if sum(1 for other in universe if other.startswith(excerpt)) > 1:
                errors.append(f"{artifact}: unit without a unique excerpt (hint needed): {unit.hint}")
            rows.append({
                "local_id": f"OB-{slug}-{index:03d}",
                "source": {"artifact": artifact, "excerpt": excerpt, "fingerprint": unit.fp, "hint": unit.hint},
                "disposition": None,
            })
    matrix = {"kind": "coverage_matrix", "schema_version": 1, "task": parent.get("id"),
              "scope": scope, "obligations": rows}
    return matrix, errors


def project_rows(matrix: dict, task: str) -> list[dict]:
    """The child's own rows to retrieve: rows whose owner_task or to is itself."""
    selected = []
    for row in matrix.get("obligations") or []:
        if not isinstance(row, dict):
            continue
        target = str(row.get("to") or "").split("#", 1)[0]
        if task in (row.get("owner_task") or []) or target == task:
            selected.append(row)
    return selected


# Integrity defects of the combined matrix as a whole (row-independent): the matrix the seed expects is itself broken.
MATRIX_LEVEL_CODES = {"matrix_task_mismatch", "matrix_unresolved", "matrix_revision_current", "coverage_matrix_missing",
                      "scope_null_with_sections"}


def _seed_status(problems: list[dict]) -> str:
    if any(p["severity"] == "defect" for p in problems):
        return "FAIL"
    return "INCONCLUSIVE" if any(p["severity"] == "unevaluated" for p in problems) else "PASS"


def assemble_seed(project: Project, parent_path: str, matrix_path: str, criterion: str) -> dict:
    """Assembles, from the current version, the canonical text of rows owned by the criterion (<task ID>#<criterion ID>) (not stored).

    Checks and assembly are scoped only to this seed's dependency closure (N-3): the contracts (core.yaml, project.yaml, distribution records),
    the parent Packet, the matrix the parent references, the criterion's child Packet, and the full scope of the selected rows' source artifacts.
    A syntax error in a Packet outside the closure does not block assembly but must be reported as `unrelated`.
    A deterministic contract defect inside the closure means FAIL and no rows are returned. With no defects but unevaluated findings or drift,
    the status is INCONCLUSIVE and no healthy seed is claimed.
    """
    from .pipeline import EXIT_CODES, PASS_MEANING, Options, Run  # avoids a circular import

    problems: list[dict] = []
    closure: list[str] = [".harness/core.yaml", ".harness/project.yaml", ".harness/distribution.yaml", parent_path, matrix_path]

    def problem(severity: str, code: str, where: str, message: str) -> None:
        problems.append({"severity": severity, "code": code, "where": where, "message": message})

    def result(rows: list[dict] | None) -> dict:
        status = _seed_status(problems)
        unrelated = []
        for path in project.source.list(project.task_root):
            if path in closure or not path.endswith((".yaml", ".yml")):
                continue
            doc = project.load(path)
            if doc.error:
                unrelated.append({"severity": "warning", "code": "unrelated_malformed", "where": path,
                                  "message": f"syntax error in a Packet outside the seed closure (does not block this seed): {doc.error}"})
        return {"status": status, "exit_code": EXIT_CODES[status], "criterion": criterion,
                "closure": closure, "rows": rows if status != "FAIL" else None,
                "problems": problems, "unrelated": unrelated,
                "note": ("Packets outside the closure were checked for syntax only; schema and wiring were not checked. "
                         "A seed is reviewer input assembly, not a verdict or acceptance."),
                "pass_meaning": PASS_MEANING}

    task, _, cid = criterion.partition("#")
    if not task or not cid:
        problem("defect", "criterion_format", criterion, "criterion must be <task ID>#<criterion ID>")
        return result(None)
    parent_doc, matrix_doc = project.load(parent_path), project.load(matrix_path)
    for doc in (parent_doc, matrix_doc):
        if doc.error or not isinstance(doc.data, dict):
            problem("defect", "seed_dependency_malformed", doc.path, f"failed to read or interpret a closure document: {doc.error}")
    if problems:
        return result(None)
    parent, matrix = parent_doc.data, matrix_doc.data
    manifest = {a["id"]: a for a in parent.get("artifacts") or [] if isinstance(a, dict) and "id" in a}
    ref = (parent.get("plan") or {}).get("coverage_matrix") if isinstance(parent.get("plan"), dict) else None
    if (manifest.get(ref) or {}).get("path") != matrix_path:
        problem("defect", "matrix_not_bound", matrix_path, f"the manifest path of parent plan.coverage_matrix ({ref!r}) is not this matrix")
    if matrix.get("task") != parent.get("id"):
        problem("defect", "matrix_task_mismatch", matrix_path, f"matrix task {matrix.get('task')!r} ≠ parent {parent.get('id')!r}")
    children = (parent.get("scope") or {}).get("children") or [] if isinstance(parent.get("scope"), dict) else []
    entry = manifest.get(task) or {}
    child_path = entry.get("path") if entry.get("kind") == "task" and isinstance(entry.get("path"), str) else None
    if task not in children:
        problem("defect", "criterion_task_not_child", criterion, f"{task} is not a declared child of the parent")
    if child_path is None:
        problem("defect", "child_unresolved", criterion, f"{task} does not resolve to a manifest task artifact with a path")
    else:
        closure.append(child_path)
        child_doc = project.load(child_path)
        if child_doc.error or not isinstance(child_doc.data, dict):
            problem("defect", "seed_dependency_malformed", child_path, f"failed to read or interpret the child Packet: {child_doc.error}")
        elif cid not in {c.get("id") for c in child_doc.data.get("criteria") or [] if isinstance(c, dict)}:
            problem("defect", "criterion_unresolved", criterion, f"{cid} is not a current criterion of child {task}")
    selected = [r for r in matrix.get("obligations") or [] if isinstance(r, dict) and criterion in (r.get("owner_criterion") or [])]
    selected_ids = {str(r.get("local_id")) for r in selected}
    scope = [i for i in matrix.get("scope") or [] if isinstance(i, dict)]
    needed = {(r.get("source") or {}).get("artifact") for r in selected}
    scope_wheres = {f"{matrix_path}/scope/{a}" for a in needed}
    # Contract and schema findings (VS0, VS1) are scoped to closure Packets only; row defects (VS2, VS3) only to the selected rows,
    # rows sharing a unit with them, the combined matrix itself, and the scope items of the selected rows' artifacts (V-2).
    # Defects in other children or other rows are outside this seed.
    run = Run(project, Options(phase="plan", packets=[parent_path] + ([child_path] if child_path else [])))
    report = run.execute()
    findings = report["findings"]
    bound = run.parents.get(parent.get("id"))
    if bound is not None and run.failed("VS2") and run.status.get("VS3") != "not_evaluated":
        # R-1: Run skips the entire Stage B if there is any VS2 defect. So that an unrelated child's resolution failure
        # does not also turn off the owner_criterion integrity check of the selected rows, Stage B is run directly for the selected rows only.
        start = len(run.findings)
        run._stage_b(bound, selected)
        findings = findings + [asdict(f) for f in run.findings[start:]]
    for finding in findings:
        if finding["severity"] != "defect":
            if finding["code"] in ("snapshot_unknown", "contract_hash_unchecked") and finding["where"] in closure:
                problem("unevaluated", finding["code"], finding["where"], finding["message"])
            elif finding["code"] == "scope_revision_differs" and finding["where"] in scope_wheres:
                # R-2: if the selected rows' artifact scope version differs from the manifest version, it is a re-check target just like in the full check.
                problem("unevaluated", finding["code"], finding["where"], finding["message"])
            continue
        if finding["stage"] in ("VS0", "VS1"):
            if finding["parent"] in (None, parent.get("id")) or any(finding["where"].startswith(c) for c in closure):
                problem("defect", finding["code"], finding["where"], finding["message"])
        elif finding["stage"] in ("VS2", "VS3") and finding["parent"] == parent.get("id"):
            rows_hit = set(str(finding["row"]).split(",")) if finding["row"] else set()
            if (rows_hit & selected_ids or finding["code"] in MATRIX_LEVEL_CODES
                    or finding["where"] in scope_wheres):
                problem("defect", finding["code"], finding["where"], finding["message"])
    for row in selected:
        if row.get("disposition") != "owned":
            problem("defect", "seed_row_not_owned", f"{matrix_path}#{row.get('local_id')}",
                    f"the disposition of a row with an owner_criterion is not owned ({row.get('disposition')!r})")
    if any(p["severity"] == "defect" for p in problems):
        return result(None)

    units_by_artifact: dict[str, list[mdunits.Unit]] = {}
    for artifact in sorted(needed, key=str):
        items = [i for i in scope if i.get("artifact") == artifact]
        path = (manifest.get(artifact) or {}).get("path")
        if not items:
            problem("defect", "row_artifact_out_of_scope", str(artifact), "the artifact of a selected row is not in the matrix scope")
            continue
        if isinstance(path, str):
            closure.append(path)
        text = project.source.read(path) if isinstance(path, str) else None
        if text is None:
            reason = "not UTF-8 text" if path in project.source.undecodable else "unreadable"
            problem("defect", "seed_artifact_unresolved", str(artifact), f"failed to resolve the source artifact ({reason})")
            continue
        # Excerpt uniqueness holds only when the artifact's full scope is enumerated.
        units, errors = mdunits.enumerate_sections(artifact, text, [s for i in items for s in i.get("sections") or []])
        for error in errors:
            problem("defect", "section_unresolved", str(artifact), error)
        units_by_artifact[artifact] = units
    if any(p["severity"] == "defect" for p in problems):
        return result(None)

    rows = []
    for row in selected:
        rid, source = row.get("local_id"), row.get("source") or {}
        if task not in (row.get("owner_task") or []):
            problem("defect", "owner_criterion_task_mismatch", str(rid), f"the Task of {criterion} is not in owner_task")
        found = mdunits.locate(str(source.get("excerpt", "")), units_by_artifact.get(source.get("artifact"), []), source.get("hint"))
        status = "ok" if len(found) == 1 and found[0].fp == source.get("fingerprint") else (
            "suspect" if len(found) == 1 else ("ambiguous" if found else "missing"))
        if status != "ok":
            problem("unevaluated", f"drift_{status}", str(rid), "the canonical text does not bind to the recorded fingerprint, so the seed is incomplete")
        rows.append({"local_id": rid, "artifact": source.get("artifact"), "part": source.get("part"),
                     "drift": status, "text": found[0].raw if len(found) == 1 else None})
    if not selected:
        # An empty reviewer input is not claimed as a healthy seed (V-8). Whether owning no rows is correct is a human judgment.
        problem("unevaluated", "criterion_owns_no_rows", criterion, "this criterion owns no matrix rows, so there is no canonical text to assemble")
    return result(rows)
