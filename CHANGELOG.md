# Changelog

This document is the change history of the **published Cairn revisions** of this repository. The latest revision comes first. An integrated description of current functionality is in the [README](README.md).

- Dates are the dates (KST) of the commits published to this repository.
- The revision of the contract (distribution files) and the revision of the companion validator `cairn_check` are separate. The validator revision is not part of the contract `content_id`.
- Existing Task Packets are each interpreted under the contract of their own `harness_snapshot`. The rules of a new revision do not apply retroactively to earlier Packets.
- All revisions are release candidates; there is no final `1.0.0` yet. No Git tags or GitHub Releases have been created.
- On 2026-11-02, the history of this repository was rewritten once to change the commit author to a GitHub noreply address. The tree, message, and date of each commit are unchanged; only the commit hashes changed. The hashes in this document refer to the new history. Existing clones must align to the new `main` after a `git fetch`.

## 1.0.0-candidate.5 — repository changes (2026-12-05, contract files changed)

- Full English translation of all human-readable text in the distribution files (`AGENTS.md`, `CLAUDE.md`, `.harness/*`), README, design notes, and `cairn_check` strings. The default language for human-readable descriptions, plans, reports, hand-offs, and comments changed from Korean to English (`AGENTS.md`, and the `language` key at the top of `.harness/core.yaml`). Identifiers, paths, and API/CLI names are unchanged.
- Because the contract payload bytes changed, `.harness/distribution.yaml` was re-identified: all seven payload hashes and the `content_id` were regenerated (`sha256:59d6badcd471824a094b51e20d33704ad833dcb0e3d285346b41883fc80116d0`; derivation documented in `.harness/distribution.yaml` — it is a fresh identifier and does not reproduce the previously published id scheme). The release label stays `1.0.0-candidate.5`. Existing Packets whose `harness_snapshot` records the previous `content_id` (`sha256:7a3d4d4f…`) resolve as `snapshot_unknown` under the new copy; see [README, 7.2](README.md#72-releases-and-distribution-identity).

## 1.0.0-candidate.5 — 2026-10-10

| Item | Value |
|---|---|
| Published commit | `1e88d51` |
| Contract | `1.0.0-candidate.5`, `contract_version` 3, Task `schema_version` 3 |
| content_id | `sha256:7a3d4d4f69a346ef9fa4c44973276a7625e52b94e9e56dde742dba5e4b5e00ca` |
| Validator | `cairn_check` 0.3.0 |
| Distribution files | 8 (5 plus newly added `CLAUDE.md`, `.harness/adapters/claude-code.md`, `.harness/adapters/codex.md`) |

### What did not change

- The four lifecycle states, roles, graph, guard names, authority intersection, the ban on producer self-acceptance, one Human Gate question at a time, Coverage Matrix, check stages VS0–VS6
- candidate.3/.4 Packets remain valid as they are.

### Added: Cross-runtime portability

- `AGENTS.md` is the single common contract for all runtimes. Claude Code reads `CLAUDE.md` (`@AGENTS.md` and `@.harness/adapters/claude-code.md`), and Codex reads `AGENTS.md` natively together with `.harness/adapters/codex.md`. Adapters describe only how to perform work; they do not change the meaning of gates, acceptance, authority, requirements, or next actions.
- Core speaks in 10 capabilities instead of tool names. Observed states are `available`, `unavailable`, `gated`, `not_checked`; handling of a missing capability is recorded separately as `alternate_path`, `not_available`, `not_run`, or `blocker`.
- State authority was limited to repository bytes, Git, Packets, evidence, and recorded user decisions. Runtime memory is not authority.
- New Packet fields: `recovery.checkpoint`, `runtime_observations`, `actor.runtime`
- Independent context is defined by properties (a different actor from the producer, no conversation inheritance, bounded input). Fork and resume are not independence.
- 12 next-action vocabulary terms and a decision order. If runtime judgments differ at a deterministic boundary, it is treated as an interpretation defect.

### Added: Knowledge lifecycle

- 7 artifact classes (canonical, operational, decision, task, evidence, raw_evidence, historical) and temperature (hot, warm, cold). Computed, not stored.
- `evidence_manifest` (authoritative, supporting, raw). CLOSED Tasks retrieve only authoritative evidence by default.
- Sealing: the Packets and evidence of CLOSED Tasks are not modified.
- Relocation ledger: historical Packets are neither modified nor moved; old paths are interpreted to new locations via the ledger. Content identity distinguishes a move from a content change.
- Recommended structure: `docs` = current documentation, `.harness` = Tasks, evidence, provenance

### Added: Project health

- `health` checks: index freshness, reference resolution, relocations, sealed writes/modifications, residual liveness, raw evidence location and size, concurrent writes, verification surface drift, adapter drift. Grades: error, warning, info, not_checked
- Residual selection fields (`id`, `owner_kind`, `owner_ref`, `due`, `inherited_from`) and the append-only `delivery.residual_dispositions` of follow-up Packets. A closing Task cannot be its own owner.
- Optional verification registry

### Added: Gates and operations

- Escalation classes: derivable / ambiguous_semantic / high_impact. No confidence scores are used. Optional `gate_class` on human_gate decisions
- New default Human Gate tag `production_effect`
- Batch recording of non-effectful decision questions (`decision_batching`)
- Attempt boundary: Packet and Git reads, next-action determination, deterministic contract checks, and capability checks are not attempts. Before file writes, test/verification runs, or externally effective commands, record first in `recovery.attempts`. **This is a contractual obligation, and this revision has no tool that automatically checks or enforces that order.**
- On close, updating the index row or recording a no-change reason (`closeout_freshness`)
- Delivery ledger: delivery facts that cannot be pre-written into the Packet, such as the close commit, are not left only in the conversation.
- Fixed telemetry vocabulary. Computable values are computed by the tool.

### Validator 0.3.0

- New commands: `next-action`, `health`, `relocations`, `evidence`
- v3 rules: evidence_manifest resolution and tier duplicates, residual id duplicates, closing-Task self-owned residuals
- A contract `contract_version` newer than the tool reports `contract_newer_than_tool` as `INCONCLUSIVE`
- Git listing handling for non-ASCII paths (`-z`)
- Attempt records are checked only against the entry schema and the `max_attempts` cap. Execution order is not checked.

### Compatibility notes

- Validator 0.2.1 may PASS candidate.5 Packets without rejecting them and without knowing the v3 rules. Use 0.3.0 or later for candidate.5 projects.
- `project.yaml` may keep using schema 1. To use `layout` and `health`, upgrade to schema 2.
- If an existing `CLAUDE.md` is present, do not overwrite it; merge instead.
- Given the candidate.4 `core.yaml` via `--contract <content_id>=<path>`, a candidate.4 Packet is checked against that contract.

### Repository changes within the same revision (contract files unchanged)

- README restructure and the addition of this CHANGELOG (`317ce12`, 2026-10-10)
- Addition of the English README (`README.en.md`) and design notes (`docs/design-notes/`) (2026-11-02)

## 1.0.0-candidate.4 — 2026-09-29

| Item | Value |
|---|---|
| Published commit | `c62c7f3` |
| Contract | `1.0.0-candidate.4`, `contract_version` 2, Task `schema_version` 2 |
| content_id | `sha256:6646a69ec53adf08f92fffc7e7a95c8567065b17b5ebf47187724b67e8fd5414` |
| Validator | `cairn_check` 0.2.1 (first published in this repository) |
| Distribution files | 5. `.harness/project.yaml` is byte-identical to candidate.3 |

### Added

- **Coverage Matrix**: a decomposed Task (a Packet with `scope.children`) points via `plan.coverage_matrix` to a single project-local sidecar. Every structural unit of the declared canonical scope is disposed as one of `owned`, `deferred`, `excluded`, `informative`. The parent plan sets `owner_task` (Stage A), and the child plan fills `owner_criterion` for its own criterion (Stage B). Each row is bound to the canonical source via an excerpt and fingerprint; when the canonical source changes, this surfaces as drift (`suspect`, `ambiguous`, `missing`).
- **No proxy observation** (`policies.proxy_substitution`): the actual usage conditions a requirement points to must not be recorded as PASS via substitute observations. The following five rules were introduced together.
  - Touch/gesture requirements are not substituted with CSS computed style or structural checks.
  - Visual and perceptual quality is not substituted with structural or accessibility check PASS. Perceptual judgments remain human observation decisions or explicitly stated residual risks.
  - Real-device/environment requirements are not substituted with desktop emulation. An unobserved target environment is not PASS without an explicit decision.
  - User-perceived latency is not substituted with provider throughput or internal metrics.
  - Primary-path requirements are not substituted with execution on the fallback path alone. Even when a fallback is allowed, actual execution observation of the primary path is required, and accepting the fallback alone requires an explicit decision.
- **Structured residuals**: residual risks are handed over as the `{risk, owner, condition}` structure. Owner-less string residuals are not accepted as closing handover.
- **`record` decisions and `local` extensions**: records not used in guards are kept as `kind: record` with a project-defined `subkind`. `local` holds project extension records that guards do not read.
- **No retroactivity**: existing Packets are each interpreted under the contract of their own `harness_snapshot`.
- **Companion validator `cairn_check`** (optional, outside the distribution files): a report-only tool that checks the deterministic integrity rules VS0–VS6. Exit codes: 0 `PASS`, 1 `FAIL`, 2 invocation error, 3 `INCONCLUSIVE`. `PASS` is not correctness or acceptance. The published 0.2.1 includes line-ending equivalence comparison, verdict/exit-code consistency, seed dependency closure, and a fix for seed false PASSes (see the revision table in [`tools/README.md`](tools/README.md)).

## 1.0.0-candidate.3 — 2026-09-21

| Item | Value |
|---|---|
| Published commit | `8628b53` (first publication) |
| Contract | `1.0.0-candidate.3` |
| content_id | `sha256:9c78d2433c5ae5e927e83e5df68f5357083584763d97a33184a429aeafe356f2` |
| Validator | none |
| Distribution files | 5: `AGENTS.md`, `.harness/core.yaml`, `.harness/project.yaml`, `.harness/task.example.yaml`, `.harness/distribution.yaml` |

- The first published revision in this repository. It includes role/node/scope-intersection authority, Human Gates for high-impact changes, the separation of verification, acceptance, and closeout, the ban on producer self-acceptance, progressive retrieval, evidence bound to candidates and scope, and conditional Git closeout.
- Repository changes within the same revision without contract file changes: adding the MIT License (`840e187`, 2026-09-21), the Korean translation of the README (`bf9f9af`, 2026-09-21), and expanding the README's design background and references (`d618abf`, 2026-09-22)
- Revisions before candidate.3 were not published in this repository.
