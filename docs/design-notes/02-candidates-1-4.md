# 2. First application and candidate.4

[Design notes index](README.md) · Previous: [1. From retrospective to mechanisms](01-origins.md) · Next: [3. Sixteen REJECTs](03-candidate5-reviews.md)

After moving the seven mechanisms into five distribution files, the contract went through an independent audit and was applied once to a real project. The observations from that application defined candidate.4's scope.

## 2.1 candidate.1–3: distribution boundary and audits

- **Distribution boundary.** Edits were made to the original in the development repository, and copy-ready distribution bundles were generated with an export tool. Extraction and design documents were not included in the distribution. The distribution carried none of the original project's paths or commits.
- **candidate.2 independent audit (2026-09-21): `CORRECTION_REQUIRED`.** blocker 0, correction 1, observation 3. The correction was that there was no navigation instruction saying "also check common requirements not linked in the Artifact Map." The sentence stating that a missing graph edge does not mean there is no relevant requirement was added here (the applicability check in the current `AGENTS.md`).
- **candidate.3 bounded re-audit (same day): `READY_FOR_FIRST_APPLICATION`.** Only the correction in question and a bounded set of regression items were re-checked, and their resolution confirmed. This verdict meant "the first real application may begin"; it was not acceptance of the public `1.0.0`. candidate.3 is the version first published in this repository.

## 2.2 Observations from the first application to Booklog

candidate.3 was applied unchanged to Booklog, a personal reading-log service, and several features were carried through to completion. Afterwards, 15 observations (BK-01–15) were frozen from the Packet and records. Observations were frozen before changing Cairn so that what had originally happened would not be rewritten by post-fix memory.

| Observation | Content | Later handling |
|---|---|---|
| BK-01·02 | When work was split into child Tasks, some canonical requirements were assigned to no child (orphaning). It did not surface at integration either | candidate.4 **Coverage Matrix** |
| BK-03 | Only the degraded fallback path was observed, not the primary path, and it was marked PASS | candidate.4 **no proxy observation** |
| BK-05 | Actual browser · gesture requirements were checked with structural inspections such as CSS computed style | No proxy observation |
| BK-06 | Structural and accessibility check PASSes were used as if they were visual-quality PASSes | No proxy observation; perceptual judgment requires human observation or an explicit residual risk |
| BK-07 | A screen required only in light mode was never viewed in a real mobile · dark environment | No proxy observation |
| BK-10 | The Human Gate correctly fired on a collection rename | Positive case. No change |
| BK-12 | Deferred residual risks had no owner | candidate.4 **structured residuals** (`risk` · `owner` · `condition`) |
| BK-13 | The Packet schema drifted slightly from task to task | Companion validator `cairn_check` |
| BK-14 | Corrections kept repeating even after acceptance. Independent review caught only defects inside the stated criteria and could not catch missing criteria themselves | Partially addressed by the Coverage Matrix. Recorded as a limitation of independent review |

BK-04 is a cross-Task semantic dependency where a later producer Task changed the meaning of a value already being written by a previously accepted consumer Task. It was raised as a schema candidate but not adopted: there was only one case and no way to detect it without an explicit link. BK-08 (feature breadth vs latency) was classified as a criteria-writing rule and BK-09 (retry termination) as a product-layer issue, so neither went into Core.

## 2.3 Research kept out

Before settling candidate.4, two directions that could expand the scope were investigated separately, and both were kept out of Core.

- **Artifact / Provenance Graph re-evaluation: `KEEP_MINIMAL_GRAPH`.** Richer relations could improve navigation, but the risk grew that the graph would become a second canonical source and edges would read like verification. It was kept as a navigation clue with four relations, and provenance stayed in typed Packet fields.
- **Judgment-aware autonomy research (including integration with the external judgment-scoring tool Jev): `EXPERIMENT ONLY`.** Using model judgment signals to modulate human approval was kept as a separate experiment outside Core and the distribution. The current contract sentence about never lowering a gate on model confidence comes from this conclusion.

## 2.4 candidate.4: one REJECT in independent review

candidate.4 (2026-09-29) added the Coverage Matrix, five no-proxy-observation rules, structured residuals, `record` decisions, and a no-retroactivity rule, and shipped a companion validator for the first time.

The first independent non-producer review was a **REJECT**. One major finding was in the validator, and the contract bytes and content_id did not need to change. After fixing only the validator, the contract was accepted in a re-review. The validator residuals the re-review passed on were fixed in 0.2.0. The first independent review of 0.2.0 was also a REJECT, and it was accepted after corrections. Its re-review produced items fixed in 0.2.1, which was independently reviewed again. What was published was 0.2.1. The present structure of keeping separate versions for the contract and the check tool (the validator is not part of the content_id) solidified here.

The real application at this point was one project. The 15 observations are evidence from that one project and do not mean the same frequency in other kinds of projects.
