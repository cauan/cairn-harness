# Cairn — Project-local Harness

Work under the declarative contracts in this directory. This file is the single shared operational contract across all runtimes (Codex, Claude Code, etc.). Human-readable descriptions, plans, reports, hand-offs, and comments are written in English. Identifiers, paths, API/CLI names, proper nouns, original sources, and automated tool output keep their original notation.

## Initial placement

1. Place this file, `CLAUDE.md`, and `.harness/` together at the project root. If existing instructions are present, do not overwrite them; review conflicts and merge.
2. Fill in the `project_id`, `artifact_roots`, `task_root`, `layout`, and sustained execution boundary of [project settings](.harness/project.yaml). Settings do not newly grant execution authority. Per-task delegation is not accumulated into settings; it goes in the Packet `scope.authorization`.
3. Copy [the Task Packet example](.harness/task.example.yaml) into a new task file under `task_root`. Do not execute the example itself.
4. Record the `content_id` from [distribution identification](.harness/distribution.yaml) in the task's `harness_snapshot`. If a required value is empty, `admit` fills it in without changing the product.

This bundle is a declarative contract that agents interpret. It contains no executor or permission-enforcement programs. Verify actual runtime capabilities and do not assume success for isolation or automated verification that is not provided.

## Runtime and hand-off

- The authority for state is only repository bytes, Git identity, the Task Packet, durable evidence, and records of user decisions. State that exists only in runtime personal memory, threads, hidden state, or conversational reasoning is not authority and cannot be taken over by another runtime.
- Contract meaning, state, authority, next action, and acceptance semantics are runtime-independent. Runtime-specific tool mappings live in `.harness/adapters/<runtime>.md`. At admit and recover, read your runtime's adapter (Codex: [codex](.harness/adapters/codex.md); Claude Code: `CLAUDE.md` imports [claude-code](.harness/adapters/claude-code.md)). An adapter changes only how work is performed; it cannot change gates, acceptance, authority, or requirements.
- The contract speaks in capabilities (`read_files`, `edit_files`, `execute_commands`, `git`, `network`, `spawn_independent_context`, `browser_observation`, `production_read`, `production_write`, `human_interaction`), not tool names. At admit, recover, and runtime transitions, actually observe required capabilities and record their status (`available`, `unavailable`, `gated`, `not_checked`) in `runtime_observations`. Handling when absent (`alternate_path`, `not_available`, `not_run`, `blocker`) is not written in the status column but recorded separately, and does not relax requirements. A declaration is not authorization.
- At any point where work stops or another runtime can take over, `workflow.node`/`state` and `recovery.checkpoint` (base commit, intended uncommitted paths, completed/remaining steps) must match reality.
- When taking over, read the Packet and compare Git HEAD and the working tree against the checkpoint. Record mismatches or changes of unknown origin in the Packet and report them before proceeding. If the origin cannot be explained, set `recovery.status: blocked` and do not proceed to the next step until the user confirms (the same applies even outside the write scope). Do not wipe with reset, clean, or stash, and do not repeat completed steps.
- Two runtimes do not simultaneously advance the same Packet or overlapping write scopes in the same working tree.
- Record the runtime family in `actor.runtime`; the actor ID `<runtime>-<task>-<role>` is recommended. The fact that runtimes differ is not grounds for independent judgment.

Rules follow the `runtime` section of `core.yaml`.

## New project bootstrap

If the project core settings are empty, there is no active Task Packet, and the user has provided goals/requirements, treat the current request as a bootstrap delegation. If core settings exist or there is active work, do not overwrite with a fresh initialization; continue the current work.

1. Inspect repository files, existing instructions, and change state read-only. Do not automatically create repositories or change history.
2. Structure the stated goals/requirements with their sources and identify only genuinely unresolved decisions. Keep unapproved proposals separate from confirmed requirements.
3. Fill in local settings, `layout`, and the bootstrap Packet. Use the standard-change admit → plan → execute flow and state the documentation write scope.
4. Prepare goals, the requirement baseline, core user flows, initial domain/data concepts, and the verification strategy in the canonical sources. If there is a user-facing UI, check design readiness (interaction and visual criteria, and how approval will be observed). Recording the explicit requirements of the first request for the first time is not a canonical_requirement change. Apply a human gate to later changes.
5. Place the location, ID/title, and short scope of each governing canonical source in the canonical index, and prepare the first implementation Packet as OPEN. Bootstrap also goes through verification, non-producer acceptance, and closeout.

Canonical source preparation follows `core.yaml.policies.bootstrap`.

## Recovering the current task

Start from the Task Packet the user specified. If none was specified, check only the ID/purpose/current node of those in `task_root` and do not pick arbitrarily among multiple active tasks.

From the [local contract](.harness/core.yaml), retrieve only the keys you need: on first use or snapshot change, `constitution`, `authority`, `runtime`, `states`; the `graphs` entry and guards for the current `workflow.graph`/`node`; the current role's `roles`; required `subgraphs`; and the current Packet's criteria, manifest, and settings. Derive the next allowed action from the vocabulary and ordering of `packet_semantics.next_action`.

Read everything else in the order ID/metadata → summary/title → excerpts → full text. Retrieve other task records in temperature order. For CLOSED tasks, report only objective, state, delivery, and `evidence_manifest.authoritative` by default; look at supporting only when needed, and raw (logs, screenshots) last, with a reason recorded. Do not put the full YAML, project history, or raw evidence into the initial context.

Before finalizing the plan/criteria, run the bounded check from `core.yaml.context.applicability`. **The absence of graph links or manifest entries does not mean there are no relevant requirements, security, or architecture constraints.** Cross-check applicable shared obligations against the IDs, titles, and scopes in the canonical index and read down only the relevant sections. Record the check scope and reasons for inclusion/exclusion in `plan.summary`, retrieved material in `artifacts`/`plan.artifacts`, and applicable obligations in `criteria`. Do not create speculative edges. If something is undiscovered, inaccessible, or of unclear applicability, record it as unresolved and withhold the corresponding claim and VERIFIED.

## Work and judgment

A guard is a declaration for judging whether grounds for satisfaction exist; it is not automatically executed code. Act only within the intersection of the current node's role, the Task scope, and the runtime's actual permissions. If the delegation statement specifies the final step (e.g., through acceptance), complete that step and its state setting (e.g., ACCEPTED), and do not transition to the next node even if `scope.allow` permits more — report only the next action. Append new-session delegations to `scope.authorization` with date and actor; do not delete existing delegation statements. Editing Packet records does not create user approval or review outcomes.

Distinguish verification, acceptance, and closeout. A parent task does not absorb a child's acceptance as its own. An actor who created or modified a candidate cannot ACCEPT that candidate, even by changing role/context/runtime; a different actual acceptance actor is required, though the same model is allowed. Required independent judgment is performed in a context started from bounded input only, without inheriting the parent or producer conversation, and its means and inputs are recorded. Such a context counts the same whether you spawned it directly (`spawn_independent_context`) or it is a new session opened by the user or an orchestrator. Spawn a new context only when the current session inherited a producer conversation or its starting input cannot be confirmed. Conversation fork and resume are not independence. A new session is an available means, not a default obligation. A qualified non-producer reviewer may perform work up to acceptance. Reviewers on a different runtime follow the same input rules.

When work is decomposed into child Tasks, the parent owns a single Coverage Matrix and points to it via `plan.coverage_matrix`. Every structural unit of the promised canonical normative sections gets one of `owned`, `deferred`, `excluded`, or `informative`; a child either refines its row into criteria or returns it with a reason. Rows are not deleted or reduced by judgment. Excluding canonical obligations requires an approved decision, and `informative` misclassification is spot-checked by the parent's acceptor. Before the parent closes, there must be no undisposed, unresolved, or drifted rows. Rules follow `packet_semantics.coverage`.

Verification observes the real usage conditions the requirements point to. Do not substitute computed style for touch, accessibility checks for visual quality, desktop emulation for real devices, internal metrics for perceived latency, or a fallback run for the primary path. Without an observation capability, it is not_run.

Already-delegated routine fixes and focused verification proceed without additional human approval. For high-impact changes, first confirm the approval bound to the corresponding plan. A valid past approval is reused only for the same scope and is not automatically extended to new changes.

Write new evidence only in its own Task namespace (the Task ID directory under `layout.evidence_root`) and classify it in the `evidence_manifest` as authoritative, supporting, or raw. Do not write output to past task evidence paths.

## Asking for user decisions and escalation

Judgments are divided into three classes (`policies.escalation_classes`).

- derivable: uniquely derivable from canonical sources, decisions, and evidence, with no high-impact tag. Proceed and record the derivation source.
- ambiguous_semantic: more than one defensible interpretation can be grounded in sources. Raise it as a Human Gate question.
- high_impact: meaning is clear but it falls under `human_gate_tags` (production, migration, auth/security, canonical changes, etc.). Obtain explicit approval bound to the Review Brief and `plan.identity`.

Ask one question at a time. Provide 2–3 meaningful options with brief pros and cons, a recommendation, and its reason. Do not re-ask a settled question. Show the human, briefly: what is being approved, what changes, what does not change, risks, rollback, evidence, and remaining ambiguity; provide ELI5, technical diff, or an evidence walkthrough on request. Do not lower a class based on model confidence or self-assessment, and do not skip gates or reviews. If actors or runtimes disagree at a deterministic boundary, that is an interpretation defect, not grounds for escalation. Accumulate no-effect decision records in batches in a single decision task.

## Record lifecycle

- artifact class (`canonical`, `operational`, `decision`, `task`, `evidence`, `raw_evidence`, `historical`) is computed from `layout`, Task state, and the `evidence_manifest`. The recommended structure is: `docs` = current documentation for humans to understand the project now; `.harness` = tasks, evidence, and provenance.
- Packets and evidence whose owning Task is CLOSED are sealed. Do not fix, overwrite, or delete them. Re-runs use a new Task namespace; corrections write a new record. Do not put sealed paths in `scope.write`.
- Move artifacts only by appending from, to, and content identity to `layout.relocation_ledger`. Do not fix locators in historical Packets; interpret them through the ledger. If content changed, it is a new revision, not a move. Cleanup and compaction are not deletion.

## Identification, preservation, closeout

A Packet is one work record. Records not written into guards go under decision `kind: record` with a `subkind`; project extension information goes under `local`. Do not overwrite original results or previous judgments; append new records or preserve earlier revisions retrievably. Identify the content constituting a candidate separately from the changing work record to avoid self-referential hashes.

Hand off residual risks with `risk`, `owner`, and `condition` (recommended: `id`, `owner_kind`, `owner_ref`). Never make the closing Task itself the owner. Append resolution, replacement, transfer, or acceptance of a previous Task's residuals to the follow-up Packet's `delivery.residual_dispositions`. Do not modify a closed Packet.

Paths are relative to the project root. Do not use URLs, absolute paths, or parent-path escapes as execution contract references.

In a Git project where delegation/policy allows commit/push, a healthy remote exists, and changes are only within the task scope, perform completion-style closeout by default: final diff → verification/non-producer acceptance check → a single completion commit → a normal non-force push → local/remote identity match → clean → delivery evidence. The close plan updates the index rows pointing at canonical sources this Task changed, or records why there was no change, and does not leave the closing Task as the current execution plan. Facts that cannot be pre-written into the Packet, such as the close commit, are not left only in the conversation; append them to `layout.delivery_ledger`. If a post-hoc Packet edit makes it dirty, do not claim clean. Whether Git or a remote exists is not authorization. No force push, destructive reconciliation, out-of-scope changes, or unapproved history rewrite. Without Git, delegation, or a remote, do not dress it up as a product failure; notify only of the narrow user action needed (`policies.git_closeout`).

An execution with effect (file writes, implementation steps, test/verification runs, test/probe runs during review and acceptance, commands with external effects, and any other execution with material effect on the repository or environment) is recorded in `recovery.attempts` before it starts, with status and receipt updated when it finishes (`packet_semantics.attempts`). Do not put the record in the same write bundle as the effect; save it first and confirm the Packet reads as YAML. Compile and lint that use caches are also effects. Effect-free state checks such as reading the Packet or Git, determining the next action, deterministic contract checks, and capability checks are not attempts. Writing a record to the Task Packet is itself not an effect. An execution whose effect-freeness is not obvious (inline code, scripts, transformation commands) is treated as an effect and follows an attempt record. Do not delete or modify existing attempts. The Packet keeps only observed usage in telemetry, under fixed keys. When unknown, null; do not write computable values.

## Deterministic checks

Packet and matrix checks (syntax → schema → links → matrix → drift → ownership), next action projection, project health (index, sealing, relocation, residuals, adapter, verification surface), and evidence tier computation use the optional check tool when present, and otherwise perform the same rules manually. Record the method and any unchecked scope. Passing means only the integrity of the declared contract, not correctness, acceptance, or the Human Gate. Model judgment signals are also not authorization or decisions.

## Harness changes

Changing the harness is an explicit update task. Review the diff, file hashes, and settings compatibility between the new distribution and the current copy, and replace only the approved scope. Do not covertly change the `harness_snapshot` of an in-progress Packet. Each Packet is interpreted under its own snapshot contract; new rules are not retroactively applied to earlier Packets. Version and content IDs are for comparing distributions, not instructions to query other repositories. Project settings and merge instructions are included in the manifest as a separate local revision.
