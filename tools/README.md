# cairn_check — Cairn companion validator

`cairn_check` is a **report-only companion tool** that computes the deterministic integrity rules of the Cairn contract (VS0–VS6) and the deterministic projections of candidate.5 (next actions, project health, relocations, evidence tier).

## Status

- A Cairn contract snapshot is a set of distribution files (candidate.5: `AGENTS.md`, `CLAUDE.md`, `.harness/core.yaml`, `.harness/project.yaml`, `.harness/task.example.yaml`, `.harness/distribution.yaml`, `.harness/adapters/claude-code.md`, `.harness/adapters/codex.md`). This tool is not among the distribution files. The tool's revision and the contract `content_id` are therefore separate identifiers.
- The tool is not authority. It does not modify Packets, Coverage Matrices, or canonical documents. It does not create lifecycle transitions, decisions, or acceptance.
- `PASS` means only that the declared contract passed the deterministic integrity checks. It does not mean correctness, product acceptance (`ACCEPTED`), or semantic sufficiency of coverage.
- The tool is optional. A human or agent can perform the rules and order of `core.yaml` `validation_contract.companion` manually. In that case, record method `manual` and the scope performed. Manual enumeration does not claim deterministic enumeration.

## Install and run

Python 3.9+ and the YAML 1.2 parser `ruamel.yaml` are required.

```sh
python3 -m pip install -r tools/requirements-dev.txt
python3 tools/cairn_check.py --version
python3 tools/cairn_check.py --project . check
```

| Command | What it does |
|---|---|
| `check [--phase plan\|close] [--packet PATH ...] [--json] [--diagnostic] [--since REV]` | Runs the VS0–VS6 checks. With `--since`, compares against the matrix at that Git revision and reports Stage A changes |
| `skeleton --parent PATH --scope PATH` | Prints a matrix draft of disposition-null rows from the scope declaration. It does not fill dispositions |
| `rows --matrix PATH --task ID` | Prints the rows a child retrieves as its own (rows whose `owner_task` or `to` is itself) |
| `seed --parent PATH --matrix PATH --criterion TASK#CRITERION` | Assembles, from the current revision, the canonical text of the rows owned by the criterion (nothing is stored) |
| `next-action --packet PATH [--git]` | The deterministic projection of `packet_semantics.next_action` (state, node, authority, Gate, candidate, actors excluded from acceptance, checkpoint comparison, next action, requires_judgment). The baseline for Claude/Codex parity |
| `health [--json] [--since REV] [--strict] [--residuals] [--today YYYY-MM-DD]` | Project health: index, references, relocations, sealed writes/modifications, residual liveness, raw evidence, concurrent writes, verification surface, adapter drift |
| `relocations [--resolve OLD_PATH ...]` | Relocation ledger checks (cycle, identity, target) and resolution of old locators |
| `evidence [--task ID]` | Per-Task evidence tier (authoritative, supporting, raw) bytes and the default CLOSED retrieval bytes |

Common options:

- `--git-rev REV`: reads Git objects with `git show` instead of the working tree (read-only).
- `--contract CONTENT_ID=PATH`: additionally supplies the `core.yaml` of another `harness_snapshot`.

Exit codes of the new commands: `health` 0 (no errors), 1 (errors; warnings too with `--strict`), 2 (invocation error). `relocations` 0, 1 (defects), 2. `next-action` 0, 1 (Packet uninterpretable), 2. `evidence` 0.

## Exit codes (check, seed, skeleton)

The first line of the human-readable summary, `verdict: … (exit N)`, and the `verdict` in JSON carry the same value as the exit code.

| Code | Verdict | Meaning |
|---|---|---|
| 0 | `PASS` | Everything evaluated passed the deterministic checks. Not correctness or acceptance |
| 1 | `FAIL` | One or more deterministic contract defects exist. `FAIL` even when unevaluated items coexist |
| 2 | Invocation error | Argument errors; a `--project` missing Cairn control files (`.harness/core.yaml`, `project.yaml`, `distribution.yaml`); uninterpretable `--git-rev` or `--since`; unreadable input files; missing `ruamel.yaml` |
| 3 | `INCONCLUSIVE` | No defects, but unevaluated or to-be-reconfirmed items exist. Not treated as success |

`INCONCLUSIVE` arises in the following cases:

- There are stages left unevaluated because of preceding stages. Not evaluating VS5 under `--phase plan` is the requested scope and does not count here.
- No Task Packet was checked at all (`no_packets`).
- There are VS4 drift reconfirmations (`suspect`, `ambiguous`, `missing`).
- The matrix scope revision differs from the manifest revision (`scope_revision_differs`).
- There is a matrix not bound to any checked parent (`orphan_coverage_matrix`).
- There are Packets or matrices whose snapshot has no contract given (`snapshot_unknown`).
- `distribution.yaml` has no `core.yaml` hash record (`contract_hash_unchecked`).
- The project contract's `contract_version` is newer than what the tool implements (`contract_newer_than_tool`).
- The run used `--diagnostic`, so completeness cannot be claimed.

In CI, treat only 0 as success. 3 means a human must check the reason for the unevaluated items.

Among the YAML documents in task_root, a document with `kind: task` but no string id, or with a duplicate id, is a defect (1). YAML that is neither `task` nor `coverage_matrix` (evidence records, empty files, kind typos, etc.) is not checked and is only listed with warning `unrecognized_yaml`.

`skeleton` exits 3 when a section fails to interpret or an excerpt is not unique. It means the draft is incomplete.

## The seed dependency closure

`seed` runs checks only on the material actually needed by the requested criterion.

- Contract: hash records of `core.yaml`, `project.yaml`, `distribution.yaml`
- The parent Packet and the matrix that the parent's `plan.coverage_matrix` points to via its manifest (if the matrix given as an argument is not that one, `matrix_not_bound`)
- The criterion's child Packet: a declared child of the parent, present in the manifest by path, and currently owning that criterion
- The source artifact of the selected rows and the artifact's entire matrix scope. Excerpt uniqueness holds only under enumeration of the whole scope

- VS2/VS3 defects of the selected rows themselves and of rows sharing the same structural units (`owner_task_not_child`, `duplicate_local_id`, `split_without_part`, etc.), defects of the entire bound matrix, and defects of the scope entries of the selected rows' artifact. A selected row must be `disposition: owned` (`seed_row_not_owned`)
- Integrity of the selected rows' owner_criterion (Stage B: `owner_criterion_dangling`, `stage_b_unrefined`). A full `check` leaves Stage B unevaluated if any VS2 defect exists. `seed` compares Stage B directly for the selected rows, regardless of resolution failures of unrelated children
- Match between the selected rows' artifact scope revision and the parent manifest revision (`scope_revision_differs`)

Defects in other children or other rows, and revision mismatches in other artifacts, are outside this seed's closure. A full `check` still reports them as FAIL or INCONCLUSIVE.

The verdict is as follows:

- Syntax, schema, or binding defects inside the closure: `FAIL` (1). No `rows` are printed.
- Missing contract acquisition, drift, or `scope_revision_differs` in the selected rows' artifact inside the closure: `INCONCLUSIVE` (3). The full text is shown, but no healthy seed is claimed.
- If no rows are owned by the criterion: `INCONCLUSIVE` (3) with empty `rows`. Whether the absence of owned rows is correct is a human judgment.
- Syntax errors in Packets outside the closure do not block this seed; they must be reported under `unrelated`. Packets outside the closure are checked for syntax only; schema and binding are not checked. Full integrity is verified with `check`.

## Line endings and encoding

- The `core.yaml` hash in `distribution.yaml` is compared against raw bytes. Raw-byte comparison happens even if the file is missing or not UTF-8.
- If raw bytes differ, it checks whether the difference is only LF/CRLF notation (CRLF→LF, or that LF→CRLF). If equivalent, it passes with info `contract_line_endings_differ`. Files mixing LF and CRLF are also equivalent if their CRLF→LF normal forms match.
- Trailing-newline differences, BOM, lone CR (including `\r\r\n`), and any other byte differences are not normalized. Such differences are `contract_hash_mismatch`.
- These comparison rules do not change the distribution `content_id` computation.
- Markdown source artifacts are enumerated line by line, so LF and CRLF originals yield the same units and fingerprints. Actual wording changes still show up as `suspect`.
- Non-UTF-8 artifacts are neither normalized nor enumerated. They are reported as resolution failures.

## Known limitations

- Only ATX headings (`#`) are recognized. Setext headings are treated as paragraphs.
- Only GFM tables starting with `|` are recognized.
- Lists and code inside blockquotes are treated as paragraph text.
- Sufficiency of scope declarations, aptness of splits, `informative` judgments, the obligation implications of criteria, sufficiency of observation, and the authenticity of human approval are not checked. This list appears in the `not_checked` section of every report.
- (Observation R-3) YAML in task_root whose `kind` is neither `task` nor `coverage_matrix` (kind typos, empty files included) leaves only warning `unrecognized_yaml` and does not affect the verdict. With only such files present, the result can be `PASS`, because the contract does not yet have a criterion to distinguish them from non-Packet YAML such as evidence records. The kinds allowed in task_root will be defined in a next contract revision; until then, check the summary's warnings yourself.

## Revisions

`cairn_check --version` prints the tool revision and the target contract together. The current tool revision is 0.3.0, targeting contract `1.0.0-candidate.5`, `contract_version` 3. Given the candidate.4 `core.yaml` via `--contract <content_id>=<path>`, a candidate.4 Packet is checked against that contract (the development repository keeps a copy with the same hash as the published one under `tools/contracts/1.0.0-candidate.4/`).

0.2.1 may PASS candidate.5 Packets without rejecting them and without knowing the v3 rules. Use 0.3.0 or later for candidate.5 projects. Each Packet is still interpreted under the contract of its own `harness_snapshot`; new contracts are not applied retroactively.

The tool revision is not part of the contract `content_id`. Fixing the tool does not change the contract revision or `content_id`.

| Revision | Changes |
|---|---|
| 0.2.0 | Line-ending equivalence comparison, verdict/exit-code consistency, seed dependency closure |
| 0.2.1 | Fix for seed false PASSes. Reports owner_criterion defects of selected rows as FAIL even when unrelated child defects exist (R-1). Reports scope revision mismatch of the selected rows' artifact as INCONCLUSIVE (R-2) |
| 0.3.0 | candidate.5: `next-action`, `health`, `relocations`, `evidence`; v3 VS rules (evidence_manifest resolution, tier duplicates, residual id duplicates, closing-Task self-owned residuals); `contract_newer_than_tool`; Git listing of non-ASCII paths (`-z`) |
