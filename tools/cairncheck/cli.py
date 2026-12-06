"""cairn_check CLI. Every command is read-only and emits its result only to standard output.

Exit codes (common to check, seed, and skeleton; health, relocations, and next-action have their own below):
  0  PASS          everything evaluated passed the deterministic checks (not accuracy or acceptance)
  1  FAIL          one or more deterministic contract defects exist (FAIL even with unevaluated findings)
  2  USAGE         invocation, input, or environment error (bad arguments, failure to read a Cairn control
                 file, input file, or revision, missing ruamel.yaml)
  3  INCONCLUSIVE  no defects but unevaluated or re-check targets exist (including no Packets checked;
                 not treated as success)

health: 0 no errors (warnings and info reported) / 1 an error exists (--strict makes warnings 1 too) / 2 usage error
relocations: 0 no defects / 1 defect / 2 usage error / 3 unevaluated (connections whose identity cannot be proven)
next-action: 0 projection computed / 1 Packet not interpretable / 2 usage error
evidence: 0
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import TARGET_CONTRACT, TOOL_NAME, TOOL_VERSION, commands, yamlio
from .pipeline import EXIT_USAGE, Options, Run
from .project import FsSource, GitSource, open_project


CONTROL_FILES = (".harness/core.yaml", ".harness/project.yaml", ".harness/distribution.yaml")


def _verify_rev(root: Path, rev: str, option: str) -> None:
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
                            capture_output=True)
    if result.returncode != 0:
        raise UsageError(f"failed to resolve {option} {rev!r} as a Git commit of {root}")


def _source(args: argparse.Namespace):
    root = Path(args.project)
    if args.git_rev:
        _verify_rev(root, args.git_rev, "--git-rev")
        source = GitSource(root, args.git_rev)
    else:
        if not root.is_dir():
            raise UsageError(f"--project {root} is not a directory")
        source = FsSource(root)
    # Do not end a run with nothing evaluated as PASS: without the Cairn control files this is a usage error (V-1).
    missing = [path for path in CONTROL_FILES if source.read_bytes(path) is None]
    if missing:
        raise UsageError(f"{source.label} is not a Cairn project root (missing files: {', '.join(missing)})")
    return source


class UsageError(Exception):
    """Invocation or input error. Exit code 2."""


def _read_input(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"failed to read the input file: {path}: {error}") from error


def _contracts(values: list[str]) -> dict[str, dict]:
    result = {}
    for value in values or []:
        content_id, _, path = value.partition("=")
        data, error = yamlio.load(_read_input(path))
        if error:
            raise UsageError(f"failed to read the contract: {path}: {error}")
        result[content_id] = data
    return result


def _summary(report: dict) -> str:
    verdict = report["verdict"]
    lines = [f"verdict: {verdict['status']} (exit {verdict['exit_code']}) · {verdict['meaning']}"]
    lines += [f"  unevaluated or re-check: {item}" for item in verdict["unevaluated"]]
    lines += [f"{report['tool']['name']} {report['tool']['version']} (target contract {report['tool']['target_contract']['version']}) · method {report['method']} · "
             f"parser {report['parser']['name']} {report['parser']['version']} (YAML {report['parser']['yaml_version']})",
             f"source {report['source']} · phase {report['phase']}" + (" · diagnostic run" if report["diagnostic"] else "")]
    for stage, info in report["stages"].items():
        count = sum(1 for f in report["findings"] if f["stage"] == stage and f["severity"] in ("defect", "recheck"))
        reason = f" ({info['reason']})" if info["reason"] else ""
        lines.append(f"  {stage} {info['name']}: {info['status']} · blocking findings {count}{reason}")
    for finding in report["findings"]:
        if finding["severity"] in ("defect", "recheck", "warning"):
            lines.append(f"  [{finding['stage']}/{finding['severity']}] {finding['code']} {finding['where']}: {finding['message']}")
    for pid, complete in report["coverage_complete"].items():
        lines.append(f"coverage complete({pid}): {'yes' if complete else 'no'}")
    lines.append(f"PASS meaning: {report['pass_meaning']}")
    lines.append("not checked: " + "; ".join(report["not_checked"]))
    return "\n".join(lines)


EPILOG = __doc__.split("\n\n", 1)[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cairn_check", description="Cairn companion validator(report-only)",
                                     epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version=f"{TOOL_NAME} {TOOL_VERSION} (target contract {TARGET_CONTRACT['version']})")
    parser.add_argument("--project", default=".", help="project root")
    parser.add_argument("--git-rev", help="read objects of this Git revision instead of files (read-only)")
    parser.add_argument("--contract", action="append", default=[], metavar="CONTENT_ID=PATH",
                        help="additionally supply a core.yaml of another harness_snapshot")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="run the VS0–VS6 checks")
    check.add_argument("--phase", choices=["plan", "close"], default="close")
    check.add_argument("--diagnostic", action="store_true", help="continue as diagnostic even after an earlier stage fails (no completeness claim)")
    check.add_argument("--packet", action="append", help="Packet path to check (repeatable)")
    check.add_argument("--since", help="report Stage A changes by comparing against this Git revision's matrices")
    check.add_argument("--json", action="store_true")
    skel = sub.add_parser("skeleton", help="emit a disposition null matrix draft from a scope file")
    skel.add_argument("--parent", required=True, help="parent Packet path")
    skel.add_argument("--scope", required=True, help="path to a YAML scope list")
    rows = sub.add_parser("rows", help="print the child's own rows to retrieve")
    rows.add_argument("--matrix", required=True)
    rows.add_argument("--task", required=True)
    seed = sub.add_parser("seed", help="assemble the canonical text of rows owned by a criterion")
    seed.add_argument("--parent", required=True)
    seed.add_argument("--matrix", required=True)
    seed.add_argument("--criterion", required=True, help="<task ID>#<criterion ID>")
    nxt = sub.add_parser("next-action", help="deterministic next action projection of a Packet (runtime-independent boundary)")
    nxt.add_argument("--packet", required=True)
    nxt.add_argument("--git", action="store_true", help="compare the working tree Git state against recovery.checkpoint")
    hl = sub.add_parser("health", help="project health (index, sealing, relocation, residual, adapter, verification surface)")
    hl.add_argument("--json", action="store_true")
    hl.add_argument("--since", help="also compare sealed path changes since this Git revision")
    hl.add_argument("--strict", action="store_true", help="make warnings exit code 1 too")
    hl.add_argument("--residuals", action="store_true", help="residual liveness only")
    hl.add_argument("--today", help="reference date YYYY-MM-DD for deadline computation (for reproduction)")
    rl = sub.add_parser("relocations", help="relocation ledger validation and old locator resolution")
    rl.add_argument("--resolve", action="append", default=[], help="old path to resolve (repeatable)")
    ev = sub.add_parser("evidence", help="compute evidence tier, bytes, and temperature per Task")
    ev.add_argument("--task")
    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE


def _dispatch(args: argparse.Namespace) -> int:
    project, notes = open_project(_source(args), _contracts(args.contract))
    for note in notes:
        print(f"note: {note}", file=sys.stderr)

    def load(path: str):
        doc = project.load(path)
        if doc.error or doc.data is None:
            raise UsageError(f"read failed: {path}: {doc.error}")
        return doc.data

    if args.command == "next-action":
        from .nextaction import project_next_action
        result = project_next_action(project, args.packet, observe_git=args.git)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result.get("error") else 0
    if args.command == "health":
        import datetime
        from .health import Health
        if args.since:
            _verify_rev(Path(args.project), args.since, "--since")
        today = datetime.date.fromisoformat(args.today) if args.today else None
        report = Health(project, since=args.since, today=today).run(residuals_only=args.residuals)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"health: {report['status']} · error {report['counts']['error']} · warning {report['counts']['warning']}"
                  f" · info {report['counts']['info']} · Packet {report['packets']} · sealed paths {report['sealed_paths']}")
            for f in report["findings"]:
                print(f"  [{f['severity']}] {f['check']} {f['where']}: {f['message']}")
            print("not checked: " + "; ".join(report["not_checked"]))
            print(f"meaning: {report['meaning']}")
        if report["counts"]["error"] or (args.strict and report["counts"]["warning"]):
            return 1
        return 0
    if args.command == "relocations":
        from .lifecycle import load_layout
        from .relocation import load_ledger, resolve, validate
        layout = load_layout(project)
        ledger = load_ledger(project, layout["relocation_ledger"], project.contracts.get(project.content_id))
        if ledger.present and not any(f["severity"] == "error" for f in ledger.findings):
            validate(project, ledger)
        if not args.git_rev and not any(f["severity"] == "error" and f["code"] != "relocation_ledger_rewritten"
                                        and f["code"].startswith("relocation_ledger_") for f in ledger.findings):
            from .relocation import baseline_check
            baseline_check(project, ledger)
        if ledger.present:
            from .health import Health
            checker = Health(project)
            checker.ledger = ledger
            checker._validated = True
            checker._sealed_retire()  # no retire of sealed records (R6-02)
            checker._packet_relocation()  # no relocation of Task Packets (R8-03)
        resolved = []
        for path in args.resolve:
            final, steps, problem = resolve(ledger, path) if ledger.present else (path, 0, None)
            resolved.append({"from": path, "to": final, "steps": steps, "problem": problem,
                             "retired": final is None and not problem})
        out = {"ledger": ledger.path, "present": ledger.present, "entries": len(ledger.entries),
               "findings": ledger.findings, "resolved": resolved}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        if any(f["severity"] == "error" for f in ledger.findings) or any(r["problem"] for r in resolved):
            return 1
        return 3 if ledger.findings else 0  # unevaluated findings (connections whose identity cannot be proven) are not a pass
    if args.command == "evidence":
        from .evidence import evidence_report
        print(json.dumps(evidence_report(project, args.task), ensure_ascii=False, indent=2))
        return 0
    if args.command == "check":
        baseline = None
        if args.since:
            _verify_rev(Path(args.project), args.since, "--since")
            base_project, _ = open_project(GitSource(Path(args.project), args.since))
            baseline = {}
            for path in base_project.source.list(base_project.task_root):
                doc = base_project.load(path)
                if isinstance(doc.data, dict) and doc.data.get("kind") == "coverage_matrix":
                    baseline[doc.data.get("task")] = doc.data
        report = Run(project, Options(phase=args.phase, diagnostic=args.diagnostic,
                                      packets=args.packet, stage_a_baseline=baseline)).execute()
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else _summary(report))
        return report["verdict"]["exit_code"]
    if args.command == "skeleton":
        parent = load(args.parent)
        scope, error = yamlio.load(_read_input(args.scope))
        if error:
            raise UsageError(f"failed to read the scope: {error}")
        matrix, errors = commands.skeleton(project, parent, scope)
        for item in errors:
            print(f"note: {item}", file=sys.stderr)
        print(yamlio.dump(matrix), end="")
        return 3 if errors else 0  # an incomplete draft is INCONCLUSIVE
    if args.command == "rows":
        print(yamlio.dump(commands.project_rows(load(args.matrix), args.task)), end="")
        return 0
    if args.command == "seed":
        seed = commands.assemble_seed(project, args.parent, args.matrix, args.criterion)
        for item in seed["problems"] + seed["unrelated"]:
            print(f"[{item['severity']}] {item['code']} {item['where']}: {item['message']}", file=sys.stderr)
        if seed["status"] == "FAIL":
            print("seed assembly refused: a deterministic contract defect exists inside the closure", file=sys.stderr)
        print(json.dumps(seed, ensure_ascii=False, indent=2))
        return seed["exit_code"]
    return EXIT_USAGE


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
