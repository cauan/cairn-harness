"""Cairn companion validator (a separate check tool outside the 5 distribution files).

A report-only deterministic-check tool. It does not modify Packets or Coverage Matrices and does not create verdicts or transitions.
"""

TOOL_NAME = "cairn_check"
# The tool version is separate from the contract version. 0.1.0 = first version accepted together with candidate.4 (commit 0c14ee5),
# 0.2.0 = pre-release closeout (N-1 newline equivalence, N-2 exit codes, N-3 seed dependency closure),
# 0.2.1 = correction of a seed false PASS (R-1 direct comparison of selected row in Stage B, R-2 re-check of selected artifact scope version mismatch),
# 0.3.0 = candidate.5 (contract_version 3): checks for next-action, health, relocations, evidence, and the v3 schema.
TOOL_VERSION = "0.3.0"
# The target contract this version implements the rules for. Each Packet is still interpreted under its own harness_snapshot contract.
TARGET_CONTRACT = {"version": "1.0.0-candidate.5", "contract_version": 3}
