# 1. From retrospective to mechanisms

[Design notes index](README.md) · Next: [2. First application and candidate.4](02-candidates-1-4.md)

Cairn did not start from a blank design. Until September 2026 there was one project (private) that had agents changing code over a long period; picking failures and responses out of that project's policy documents, acceptance records, raw run data, and post-mortem was the starting point. This document summarizes that extraction process (2026-09-21).

## 1.1 Method

1. From the original project's records, "what nearly went wrong, and what stopped it" was extracted case by case (R01–R28).
2. For each case, the nature of its evidence was distinguished: **direct** (read from the raw record), **report at the time** (statements in result documents of the time), **retrospective** (post-hoc analysis), **policy** (declarations of rules at the time), and **design** (decisions already approved by the user). Reading a report was never written up as if the raw data had been re-computed.
3. For each case, the generalizable principle and where it would live (core · reusable pattern · adapter · project-specific) were written down **as candidates only**.
4. After cross-checking the raw records once more (P0 phase), overlapping cases were merged into seven mechanisms (UM-01–07).

## 1.2 Representative failures extracted from the cases

| Case | What happened | Generalized principle |
|---|---|---|
| R01 | Every routine change waited for approval. The post-mortem classified 49 of 59 human-intervention clusters recorded in documents as routine (not the actual message count) | Work inside an already-delegated scope proceeds autonomously; only high-impact changes go to a person |
| R04 | Even after accepting four child corrections, the whole project was still OPEN | Child acceptance is not parent acceptance |
| R05 | PASS · commit · push got mixed up with acceptance or closeout | `VERIFIED ≠ ACCEPTED ≠ CLOSED` |
| R06 | A documentation commit was added after the accepted commit | Compare the identity of what was verified and what was delivered separately |
| R08 | Machine checks were PASS, but a question the user needed was actually missing. An independent review produced a FAIL, and it recurred even after the first fix | Independent review judged against the actual outcome; the original FAIL is preserved |
| R09 | The producer's self-assessment could contaminate the reviewer | Give the reviewer the raw material, not self-assessments or persuasion |
| R10 | A child agent launched in a new context read files outside its scope | Logical independence and actual access control are different. Do not overstate isolation |
| R12 | A termination event was lost, and re-running an execution with unclear start/end could duplicate it | Do not automatically re-run external effects that are unclear |
| R16 | After many regression PASSes, an exhaustive audit found three defects with independent causes | Test counts and mapping completeness are not correctness |
| R19 | A document link marked "not always loaded" dragged the development history into the runtime context | Separate the current contract from history; retrieve progressively, only as much as needed |
| R22 | Retrospective analysis values: +3,188 lines of parallelization-support code vs +403 lines of product code, 5 state inconsistencies | Keep only the minimal machinery that prevents actual failures |
| R28 | Product-specific 7 Skills, domain records, quantity constants | Excluded from Universal rules |

R22's figures are values produced by the retrospective at the time and were not re-computed for this document. They were not used as evidence that the entire management structure was waste either.

## 1.3 The seven mechanisms

| ID | Name | Failure it blocks | Strength |
|---|---|---|---|
| UM-01 | Bounded authority with explicit escalation judgment | A task permission spreading into criteria relaxation or blanket authority, or demanding fresh approval for each delegated item | Invariant |
| UM-02 | Claims bound to artifacts and explicit applicability | What was verified differing from what was accepted or delivered, or a new success covering a past failure | Invariant |
| UM-03 | Verification, acceptance, and closeout per scope | Mistaking PASS for acceptance, child acceptance for parent acceptance, or acceptance for closeout | Invariant |
| UM-04 | Independence of required judgments | The producer's self-assessment passing as independent judgment, or the fixer accepting their own fix | Invariant (when independent judgment is required) |
| UM-05 | Verification scaled to risk and scope | Mistaking check counts for correctness, or repeating an exhaustive audit even for trivial changes | Default policy |
| UM-06 | Bounded recovery by comparing what actually ran | Re-running effects already started after an interruption, or retrying until it passes | Reusable pattern |
| UM-07 | Minimal canonical context with derived navigation | Reading a stale hand-off as current authority, or reading the entire history to find one section | Default policy |

Strength is not a maturity stage. **Invariant** is a rule without which the meaning of authority or judgments cannot stand; **Default policy** is a rule a project may override by declaring a different bounded policy; **Reusable pattern** is a procedure invoked only when needed. Actual enforcement and observation means were left to the runtime adapters.

These seven are the backbone of the current Cairn contract. The authority intersection (`Role ∩ Node ∩ Scope`), the four states, non-producer acceptance, Human Gates, binding evidence to candidates, and progressive retrieval each came from here.

## 1.4 What was not brought over

| What the original project had | Disposition | Reason |
|---|---|---|
| Human acceptance at every major step, fixed repetition counts (e.g. 3 times), a final audit every time | Excluded | They were the workload and the user's standard at the time. If needed, they belong in project settings |
| Large snapshots, duplicated ledgers, a parallel executor | Excluded | Their failure-preventing meaning can be kept in UM-01–07. There is no universal-effect data to justify the management scale |
| A rule of running all 9 roles in separate sessions | Excluded | Independent judgment needs context separation, but a new session is only one of several means |
| Git-SHA-only identity | To the adapter | The meaning of identity belongs in Core; the concrete means varies by runtime and repository |
| Graph DB, vector search, exhaustive summarization | Excluded | The Artifact Graph is kept only as a navigation clue derived deterministically from explicit references in the canonical source |

## 1.5 What this phase does not claim

- The effect of Review Briefs, the necessity of per-role independent sessions, the recovery rate achievable by hand-off alone, and the actual token savings of the Artifact Graph were not measured.
- The original project's test suite or raw runs were not re-executed. The extent to which raw records were read was written down separately per case.
- The judgment that general changes in a small project (Booklog) would be lightweight under these seven mechanisms was a **design-time burden assumption**. The actual application results are in [the next document](02-candidates-1-4.md).
