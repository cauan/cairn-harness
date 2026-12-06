# Cairn runtime adapter — Codex

This file only maps the capabilities of the common contract (`AGENTS.md`, `.harness/core.yaml`) to Codex tools. It does not change gate, acceptance, authority, requirement, or next action semantics. On conflict, the common contract prevails. The runtime family is `codex`; the recommended actor ID prefix is `codex`.

## Entry points

- Codex reads `AGENTS.md` files concatenated from the Git root down to the current directory. The default upper bound is 32 KiB (`project_doc_max_bytes`); beyond it, later instructions are dropped. Even with project-local sections added, keep `AGENTS.md` comfortably under this limit.
- Do not put `AGENTS.override.md` in a Cairn project. In Codex it overrides the same directory's `AGENTS.md`, but Claude Code does not read it, splitting the meaning.
- `CLAUDE.md` and `@path` imports are not interpreted by Codex. Common rules must live only in `AGENTS.md`.
- Read this file at admit·recover.

## Capability mapping

| capability | Codex means | How to observe |
|---|---|---|
| read_files | File reads·shell read commands | Reading the target file |
| edit_files | File editing (apply_patch, etc.) | unavailable if sandbox is `read-only` (gated upon approval) |
| execute_commands | Shell inside the sandbox | Sandbox mode and approval policy. Gated if it needs to go outside. The shell may reconfigure PATH as a login environment, so invoke project tools by repository-relative or absolute paths and observe with `command -v` |
| git | `git` in the shell | Run `git status`. If `.git` writes are blocked, commit is unavailable or gated |
| network | Shell networking | May be blocked by default in the sandbox. Observe with an actual request |
| spawn_independent_context | A new `codex exec` process (not `exec resume`·`fork`), or a subagent that does not receive the parent conversation, given only a bounded task | Independent context section below |
| browser_observation | An actually connected browser tool, or browser automation in the shell | Actual screen observation. unavailable if absent |
| production_read / production_write | Shell execution with delegated CLI·credentials | Not used without a plan·delegation·Gate. Usually gated |
| human_interaction | Questions in the interactive TUI | unavailable in non-interactive `codex exec` → leave the question in the Packet and blocker |

## Independent context

- `codex fork`, `codex exec resume`, and continuing a previous thread inherit the parent conversation, so they are not `spawn_independent_context`.
- Launch the reviewer as a new `codex exec` session or a subagent given only a bounded task. If unsure whether the subagent receives the parent conversation, use a new `codex exec`. Limit input to the frozen candidate identifier·criteria·contract excerpts·original basis paths, and do not include producer reasoning. Record the means used and the input list in `independence`.
- Instruct the reviewer not to modify the candidate. Move the reviewer's records verbatim into Packet `decisions`.

## Attempt recording order

- Do not put the Packet's attempt record and the artifact·evidence changes in a single `apply_patch`. Apply the attempt-record patch first, confirm the Packet parses as YAML, then modify artifacts or run validation.
- Checks that use caches, like `python3 -m py_compile`, also run after an attempt.
- Shell commands runnable before an attempt are very narrow: single lookup commands with only literal arguments (`git` queries, `cat`·`head`·`ls`·`wc`·`grep`·`sed -n '<line>p'`, `find` without actions, `command -v`, the project's deterministic check tools) and those joined with `;`·`&&`·`|`. Write paths one by one.
- Variables·`$?`·`$(…)`·globs (`*`)·`for`·`if`·`test`·`[`·`find -exec`·`sh -c`·assignments·inline code are judged as effect-possible even for read purposes. If such a lookup is needed, record the attempt first. Reading the Packet with `python3`·`ruby` inline code also comes after an attempt.

## Memory and records

- Codex threads·session history·memory are not authority. State needed to resume lives in the Packet·Git·evidence.
- Commit attribution follows Codex conventions. The `git_closeout` policy is the same.

## Optional enforcement means

You can narrow the sandbox writable root to block writes to sealed paths. This is an auxiliary means, not a substitute for contract compliance, and is not a Core requirement.
