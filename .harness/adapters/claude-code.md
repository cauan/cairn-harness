# Cairn runtime adapter — Claude Code

This file only maps the capabilities of the common contract (`AGENTS.md`, `.harness/core.yaml`) to Claude Code tools. It does not change gate, acceptance, authority, requirement, or next action semantics. On conflict, the common contract prevails. The runtime family is `claude_code`; the recommended actor ID prefix is `claude`.

## Entry points

- `CLAUDE.md` imports `@AGENTS.md` and this file. Since Claude Code does not read `AGENTS.md` directly when `CLAUDE.md` exists, do not remove this import: the common contract would not load.
- Do not put Cairn rules in `CLAUDE.local.md`, `.claude/rules/`, subdirectory `CLAUDE.md`, or auto memory. Codex cannot read them.

## Capability mapping

|capability|Claude Code means|How to observe|
|---|---|---|
|read_files|Read·Grep·Glob|Reading the target files|
|edit_files|Edit·Write|unavailable if the permission mode is plan|
|execute_commands|Bash|available or gated depending on the permission mode·sandbox·deny rules|
|git|`git` via Bash|Running `git status`|
|network|WebFetch·Bash networking|Whether an actual request succeeds. unavailable on failure|
|spawn_independent_context|A named **non-fork** subagent via the Agent tool (e.g., general-purpose), or a separate new `claude -p` process|Independent context section below|
|browser_observation|An actually connected browser tool (browser MCP, running Playwright, etc.)|Tool list and actual screen observation. unavailable if absent|
|production_read / production_write|Bash execution with delegated CLI·credentials|Not used without a plan·delegation·Gate. Usually gated|
|human_interaction|AskUserQuestion in an interactive session|unavailable in `-p` non-interactive → leave the question in the Packet and blocker|

## Independent context

- Interactive sessions have fork mode on by default. Fork subagents and the `subtask` command inherit the entire parent conversation, so they are not `spawn_independent_context`.
- Launch the reviewer with an explicitly specified non-fork subagent type. Limit input to the frozen candidate identifier·criteria·contract excerpts·original basis paths, and do not include producer reasoning or self-assessment. Record the subagent type used and the input list in `independence`.
- If unsure, use a separate `claude -p` process (a new session, not resume·continue).
- Instruct the reviewer not to modify the candidate, and move the reviewer's written verdict verbatim into Packet `decisions` without summarizing.

## Attempt recording order

- Finish the attempt-record Edit first, confirm the Packet parses as YAML, then write artifacts or run validation. Do not issue the record and effect tool calls in parallel within the same response.
- Writing scratch files outside the work tree (including `>` redirection) is also an effect. When splitting a large file before an attempt, do not cut it into scratch; use Read's offset·limit or `sed -n` output.
- Before an attempt, use Read·Grep·Glob tools first. Before an attempt, Bash may be used only for single lookup commands with only literal arguments (`git` queries, `ls`·`wc`·`sed -n '<line>p'`, `command -v`, the project's deterministic check tools) and those joined with `;`·`&&`·`|`.
- Variables·`$?`·`$(…)`·globs (`*`)·`for`·`if`·`test`·`find -exec`·`sh -c`·assignments·inline code are judged as effect-possible even for read purposes. If such a lookup is needed, record the attempt first. Reading the Packet with `python3`·`ruby` inline code also comes after an attempt.

## Memory and records

- Auto memory·session history·TodoWrite are not authority. Do not store work state or Packet content only there. Put state needed to resume in the Packet·Git·evidence.
- Add Claude Code's Co-Authored-By trailer to commits. The `git_closeout` policy is the same.

## Optional enforcement means

To block writes to sealed paths, the project may reject Edit·Write target paths with a PreToolUse hook. This is an auxiliary means, not a substitute for contract compliance, and is not a Core requirement.
