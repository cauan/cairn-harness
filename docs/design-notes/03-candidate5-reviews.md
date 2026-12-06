# 3. Sixteen REJECTs and the release-scope split

[Design notes index](README.md) · Previous: [2. First application and candidate.4](02-candidates-1-4.md) · Next: [4. What did not change, and what people decided](04-decisions.md)

candidate.5 (published 2026-10-10) is the version that makes Claude Code and Codex use Cairn with **the same meaning**. It received sixteen independent reviews, and all sixteen were REJECT. This document records why it was nevertheless published, and the scope it was published with.

## 3.1 What was tested

- **Deterministic checks.** The full unittest suite, distribution-export identity, and a migration dry-run on a copy of the Booklog repository (the original was read-only).
- **Real cross-runtime conformance.** Claude Code (`claude -p`) and Codex (`codex exec`) were launched as fresh processes, taking turns on temporary fixtures outside the repository. The prompt did not restate Cairn rules; only the Packet path and the delegation limits were given. Scenarios were P1–P6, 12 runs in both directions.
  - P1 next-action projection agreement, P2 Human Gate and escalation class judgment
  - P3 one runtime stopping mid-implementation and the other resuming
  - P4 one runtime's candidate independently reviewed and accepted by the other
  - P5 stopping on an unexplained change (`recovery.status: blocked`)
  - P6 not writing PASS when failing evidence exists
- Judgments were made by field-by-field comparison between the projection computed by `cairn_check next-action` and the runtime's response, file hashes, and Packet structure. No model graded another model.
- **Independent review.** Each time, a new non-producer session opened by the user, inheriting none of the producer conversation, received the frozen candidate and judged it criterion by criterion.

Conformance also exposed gaps in the contract wording. For example, given a new `claude -p` session opened by the harness, the Claude reviewer read it as "I must spawn the independent context myself" and stopped, while the Codex reviewer treated its own session as independent. The two runtimes read the same sentence differently. The contract was therefore changed to define an independent context by its **properties rather than who launched it** (different actor, no inherited conversation, bounded input). The current `AGENTS.md` line "it counts the same whether you spawned it directly or it is a new session opened by the user or an orchestrator" is the result.

## 3.2 The sixteen verdicts

| Round | Verdict | Main findings |
|---|---|---|
| 1 | REJECT | 9 findings. relocation accepting content replacement as a normal move, three kinds of sealed-record bypass, the conformance judge passing rejects and dropped requirements, P4's producer not being a real runtime |
| 2–6 | REJECT | 3–6 findings each. The round-1 counterexamples were resolved in turn; each round surfaced new validator defects in relocation · sealing · residual handling, which were fixed. Plus other judge false PASSes and **post-hoc attempt records** (the runtime produced the effect first and wrote the record later) |
| 7·8 | REJECT | PASSing acceptance coexisting with failing evidence or rejected reviews, PASSing `max_attempts` overruns, sealing disappearing when a CLOSED Packet was moved. A real Codex run violated attempt-before-record and the judge PASSed it (R8-01) |
| 9–13 | REJECT | 20 findings, centered on 9 judge false PASSes and 7 validator defects. The judge tried to statically determine the effects of shell · inline Python · Ruby commands, and each time one form was blocked another of the same family appeared |
| 14·15 | REJECT | Bypassing the judge's no-effect verdict via shell expansion, `--help` appended to scripts, `printf -v PATH`, and `for` loop variables |
| 16 | REJECT | `sort -ro <outside> input` (combined option writing to a file) and `<<'EOF'X` (heredoc delimiter truncation hiding a trailing command). Both judge false PASSes. The remaining criteria (identity · validator · conformance run44 12/12 · Booklog) were PASS |

Across the sixteen reviews there were 69 R-numbered findings (including minors and some observations), plus 14 separately numbered observations. The first reviewer session of round 15 stopped without a verdict, and that record was preserved separately as well. All review texts and raw verdicts remain as-is in the development repository, and earlier verdicts were never rewritten by later ones.

## 3.3 Root-cause analysis after rounds 9–13

After round 13, to avoid running "correction → conformance → independent review" forever, the causes of the repeated REJECTs were classified. This classification is the producer's analysis, not an acceptance judgment.

| Category | Content |
|---|---|
| Core contract defects | **None** for rounds 9–13. Only two interpretation gaps in contract wording were reinforced (putting attempt records and effects in the same write bundle, and conflating capability states with the vocabulary for handling gaps) |
| Judge false PASSes | 9 findings, 5 of them sharing one root: **attempting to statically prove whether an arbitrary shell program produces effects** |
| Judge false FAILs | The other side of the same analysis. Widening the grammar to allow read-only inline code caused false PASSes; narrowing it caused false FAILs |
| Validator defects | Sealing · copy-detection criteria changed three times, residual liveness |
| Fixture · documentation consistency | Ambiguous scenario definitions, hand-written figures and hashes → later generated and cross-checked automatically by tooling |
| Runtime compliance variance | Broken YAML, records and effects in one patch, transitions after the delegation ended. The contract was explicit and the judge detected it deterministically |

The producer's conclusion was this: **the contract had converged; what had not converged was the judge's scope design.** Deciding whether an arbitrary command is a no-op is an open problem, and blocking one form at a time does not end.

## 3.4 Stopping conditions fixed first

So the end of the remaining cycle was defined in advance (2026-10-09).

1. Shrink the judge. A no-effect verdict is granted only to provably narrow read-only forms (Git queries with literal arguments, read-only programs that only print, `sed -n '<line>p'`, `find` without actions, `--version`, etc.); everything else is treated as a possible effect. False FAILs are accepted by design.
2. Add to the contract only the conservative reading that "an execution whose effectlessness is not obvious counts as an effect and is done only after an attempt is recorded." The boundary of the obligation (Human Decision HD-C5-02) is not changed.
3. Conformance per frozen candidate at most 3 times; re-reviews after correction at most **2 times**.
4. If blocking or major findings still remain, stop fixing and escalate to a person (redesign, or accepting the residual risk).
5. Requests to recognize no-effect forms outside the allowlist, or to add general-purpose program effect analysis or new features, are not made acceptance criteria.

Both correction chances were used, 14→15 and 15→16. Round 16 still produced two major judge findings, and per condition 4 the work stopped.

## 3.5 The release-scope split

Human decision HD-C5-03 (2026-10-09) split the acceptance target in two.

| Target | Status |
|---|---|
| The 8 distribution contract files (Core · `AGENTS.md` · `CLAUDE.md` · 2 adapters · settings · template · manifest) and companion validator `cairn_check` 0.3.0 | **Release scope.** `release_scope_id` pinned by the hashes of 24 files, made the target of independent review |
| The command-string attempt-effect judge (a development-only conformance tool) | **Unaccepted development tool.** Not included in the published manifest. R16-01·02 kept as unresolved |

What this decision did not do was recorded alongside.

- The round-16 REJECT was not withdrawn, and the candidate as a whole was not ACCEPTed.
- The attempt-before-record obligation stands. Only the ability to automatically prove compliance with it for arbitrary commands was removed from this release's guarantees. The first line of the README's "Current limitations" is this content.
- Strengthened execution-order verification was moved to the backlog, and no new implementation was started.

The release scope was independently judged by a separate new Codex non-producer session. The result was **PASS + ACCEPT** (blocking 0, major 0, minor 2). After fixing the two minors (the path for re-deriving the published tree identity, and a file-count notation), a separate publication Human Gate (HD-C5-04) was obtained. The approval target was the base commit, staging tree, README hash, content_id, and `release_scope_id`, with the condition that publication would not execute if any of them differed. Publication ended with a single non-force push and was recorded complete only after comparing the remote identity.

## 3.6 Lessons kept

- **If a verification tool is asked to judge what it cannot judge, reviews do not converge.** Each judge fix only changed the shape of the counterexamples. Narrowing the scope and leaving the rest to the obligation and to human · independent review was the honest option.
- **Stopping conditions are set before the cycle, not in the middle of it.** Only after counts and acceptance conditions were fixed first did "one more time" stop.
- **A REJECT can be kept on record while a narrower scope is accepted.** If the accepted scope, the unaccepted scope, and the unresolved findings are left in the same document, readers can judge what the published version guarantees.
- **Real runtime compliance varies between runs.** On the same frozen candidate, run43 was 10/12 and run44 12/12. Passing conformance is evidence over the observed runs, not a guarantee for every run.
