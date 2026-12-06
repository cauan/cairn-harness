# 4. What did not change, and what people decided

[Design notes index](README.md) · Previous: [3. Sixteen REJECTs](03-candidate5-reviews.md)

This document summarizes candidate.5's design decisions. Most decisions compared two or three options with their trade-offs and picked one. Decisions escalated to a person were asked one question at a time, and the answer and grounds were recorded verbatim.

## 4.1 What was not overturned

candidate.5 started with candidate.4's following decisions left in place.

- Authority = role ∩ node ∩ scope, no self-acceptance, Human Gate categories, one question at a time
- The four lifecycle states (OPEN · VERIFIED · ACCEPTED · CLOSED). **No new state is added**
- The Coverage Matrix (project-local sidecar; drift is computed, not stored), check stages VS0–VS6
- The Artifact Graph as a navigation clue with four relations, provenance in Packet fields
- Model judgment scores (the external tool Jev) as an experiment outside Core
- The validator is not authority, semantic judgment, or acceptance

The order for adding new requirements was also fixed: **reuse → policy sentence → validator check → small optional schema → new artifact → subsystem.** If an earlier step solves it, do not go further down.

## 4.2 candidate.5's design decisions

| Decision | What was chosen | What was not, and why |
|---|---|---|
| Artifact class representation | Path layout declaration + per-Task `evidence_manifest`. Class and temperature are computed, not stored | Per-file front matter (impossible for log · png, would rewrite history bytes), central registry (a missed update is itself drift) |
| Document relocation | Append-only relocation ledger (`from` · `to` · content identity) | Rewriting historical Packets' paths (retroactive change to accepted provenance), stubs or symlinks at old paths (bytes change; symlinks are banned at the distribution boundary) |
| Historical evidence immutability | Contract + deterministic detection (when the plan's write scope is declared, and on actual modification before close) | Convention only (violations actually occurred), file permissions or hook enforcement (runtime · OS dependent, so it cannot be in Core; documented only as an adapter choice) |
| Lifetime of residual risks | Append-only dispositions in later Packets + computed liveness | Editing the original residual's status (editing a CLOSED Packet), a central residual registry (stored state drifts) |
| Project health | Per-Task `check` plus a separate `health` command. Hard errors only for certain violations | Treating everything as errors (historical states of existing projects would FAIL forever, killing the signal) |
| Runtime adapters | One common contract `AGENTS.md` + `CLAUDE.md` (a two-line import) + per-runtime adapter files | `AGENTS.md` alone (some Claude Code sessions cannot read it), embedding the mapping in `CLAUDE.md` (runtime sentences mixed into the common contract) |
| Meaning agreement across the two runtimes | Deterministic boundaries computed by `cairn_check next-action`; both runtimes must produce the same projection. Divergence at a deterministic boundary is a defect, not escalation | Natural-language contract only (divergent readings undetectable), designating one runtime as the reference (not an official dual-runtime) |
| Judgments escalated to people | Three classes set by structural triggers (derivable · ambiguous_semantic · high_impact). No confidence scores | Modulating gates with model confidence. In the surveyed literature, agents' self-predictions diverged sharply from actual success rates, and agreement with human judgment held only with calibration data |
| Telemetry · delivery records | Fixed keys, null when unobservable. Facts that cannot be pre-written into the Packet, like the close commit, go into an append-only delivery ledger | Agents writing computable values (the tool computes them), leaving facts only in conversation |

## 4.3 What people decided

| ID | Date | Question | Decision |
|---|---|---|---|
| HD-C5-01 | 2026-10-08 | Version label and `contract_version` | `1.0.0-candidate.5` + `contract_version` 3. Old Packets are backward compatible; a forward incompatibility is stated for new Packets being unreadable by old validators. Not raised to `rc.1` before real conformance and the Booklog migration dry-run. Six follow-up conditions (compatibility matrix validation, meaning pinning, bidirectional conformance, Booklog read-only, independent review after freeze, publication as a separate gate) were bound into the acceptance criteria |
| HD-C5-02 | 2026-10-09 | The boundary of attempt-before-record | Keep the obligation to record before effectful executions. Packet · Git reads, next-action projection, deterministic contract checks, and capability checks are not attempts. An order judge and regression fixtures were built and re-run on both runtimes |
| HD-C5-03 | 2026-10-09 | How to proceed after the round-16 REJECT | Release-scope split ([3.5](03-candidate5-reviews.md#35-the-release-scope-split)) |
| HD-C5-04 | 2026-10-10 | Publication | A single-commit non-force push bound to exact identities (base · tree · README hash · content_id · `release_scope_id`). Do not execute if any of them differs |

Each decision record also states "what this decision did not approve." For example, HD-C5-01 settled only the version notation; it was not approval of contract content or acceptance of the candidate. HD-C5-04 was execution authority, and publication completion was recorded only after the actual push and remote identity comparison.

## 4.4 Errata

When an earlier sentence turned out to be wrong during implementation, an erratum was appended instead of editing the original.

- **E-1 (2026-10-08).** The compatibility analysis said "old validator 0.2.1 rejects new Packets at the schema stage," but in fact it did not reject them and PASSed them without knowing the new rules (under-checking). The first line of the CHANGELOG's "compatibility caution" comes from this erratum.
- **E-2 (2026-10-09).** The sentence "the effect possibility of commands inside the allowlist was closed by per-form option checks" was disproven by counterexamples in the round-16 review. The judge is not a release guarantee, so the published contract did not change.
