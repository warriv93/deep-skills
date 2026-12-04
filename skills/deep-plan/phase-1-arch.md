# Phase 1 — Deep Modular Architecture & Verification Contract

## Architecture

`architecture.draft.md` exists → reconcile it against the signed-off `spec-brief.md` first and build on what survives; delete it once `architecture.md` is written.

Run `/codebase-design` to shape the feature into deep modules:

- Single responsibility per module, narrow interface (1–3 methods).
- Dependencies injected through constructors, so core logic is pure and testable without heavy mocks.
- Seams that let each slice be built and tested in isolation.
- Platform constraints confirmed in Phase 0 honored (edge, serverless, document store…).
- Built on `CONTEXT.md`, ADRs and the recon note's reuse list; view/state seams derived from the signed-off mock (UI work).
- A mechanism an earlier milestone added to clear a review finding is reused here only when the user asks for it.

Write the result to `.deep-plan/architecture.md`: modules, interfaces, seams, and which existing code each reuses. Phase 2 plans from this file and the event model.

**Names** are settled here: `architecture.md` names every new class and public method, each matched to its nearest existing counterpart in the repo and its suffix convention (a framework service class ends in `Service`; a plural noun reads as a collection). Flows that run side by side take one verb per step, the same on both sides, and each method name and role word (`Sender`, `Router`) means one thing. Done when no name is left to a slice: renaming after review costs a commit per stacked PR and can drop an approval.

## Pin the verification contract

The **contract** is the gate set, pinned as `.deep-plan/contract.cmds`: one `<name>: <command>` line per gate, run from the repo root by `scripts/gates.sh` (SKILL.md, Contract runs). `gates.sh .` alone lists the gates it detects (test, lint, typecheck, format, coverage); write those into the file, and add a line for each CI job that gates a PR and that no detected gate covers (build, e2e). The install command and the single-test-file command are templates, so they go on the ledger instead.

### Longevity gates

Three more gates keep the code from rotting between reviews, each failing with output that names its fix. Decide once, here, which the repo gets: one too small for a gate to pay off (a script, a prototype) gets none. A gate the repo already runs is pinned as it is; a new tool is added only when the repo's package manager or build installs it. `architecture.md` gets a **Longevity gates** section: each gate's one-line why, or why it was skipped.

- **dup**, any stack jscpd reads (JS/TS, Java, Kotlin, Swift…): `dup: ~/.claude/skills/deep-plan/scripts/new-clones.sh . <base branch>`. It fails only on clones the base branch lacks, so existing duplication never blocks it, and prints each new clone with its fix.
- **boundaries**, when `architecture.md` names modules or layers: one rule per forbidden dependency in the stack's tool (dependency-cruiser or eslint `import/no-restricted-paths` for JS/TS, ArchUnit or Konsist tests inside the test gate for JVM), each message naming the rule and the fix: `domain must not import infra: depend on the port in domain/ports`.
- **size**: limits as errors in the linter the repo already runs (eslint `max-lines-per-function` and `complexity`, detekt `LongMethod` and `CyclomaticComplexMethod`, SwiftLint `function_body_length` and `cyclomatic_complexity`). Today's violations go into the linter's baseline (`eslint --suppress-all`, detekt's baseline, `swiftlint --write-baseline`), so only new code must meet the limit. An inline suppression carries its reason, enforced in eslint by `@eslint-community/eslint-comments/require-description`.

Done when `gates.sh .` exits 0.

Install `/setup-pre-commit` and `git-guardrails-claude-code` if the repo lacks them.

## Event model

The architecture as the user meets it, step by step, corrected by the user before Phase 2 cuts a single slice. `<model>` is `.deep-plan/event-model.json`, or `event-model-<milestone>.json` where `.deep-plan/` holds planning files of several milestones.

1. **Write `<model>`** from `architecture.md` and `spec-brief.md`:
   - `title`, `summary`; `stream`, the event stream's name; `lanes`, the actors and screens, top to bottom.
   - `slices`, left to right, one per user-visible step: `{id, title, new, screen?, command?, event?, view?, viewNote?, outcome?}`, with `screen` and `outcome` as `{lane, lines}`. A step that exists today is `new: false` (drawn grey) under its name in the code, from the recon note; each new command, event and view (read model) carries its name from `architecture.md`.
   - `specs`, per new slice: `{slice, title, cases: [{given, when, then, pin}]}`, `pin` the test that will pin the case (`Class.method`), empty while none does.
   - `holes`: what the model shows the architecture leaves open.
2. **Render:** `python3 ~/.claude/skills/deep-plan/scripts/event-model.py build <model>` writes `<model>.html` beside it (`INVALID` lines name the schema errors to fix); then serve it detached, so it outlives a subagent: `nohup python3 ~/.claude/skills/deep-plan/scripts/event-model.py serve <model> > "${TMPDIR:-/tmp}/<slug>-event-model.log" 2>&1 &`. The `SERVING <url>` line in that log is a page that saves the user's notes to `<model>-notes.json`; while that URL answers, reuse it. Give the user that URL. Under `/orchestrate-deep-plans` also register the built page, `artifacts+={"phase":"architecture","name":"Event model","path":"<model>.html"}` with `path` from `.deep-plan/`, and give its Podium link: the Podium can't save notes, so a note made there shows as JSON for the user to paste into the chat. A mobile user gets a screenshot instead.
3. **Iterate:** ask the user to click a slice, box, spec case or hole and leave a note. For each note without a `reply`: revise `architecture.md` and the model together, then set its `reply` in the notes file to what changed, or why nothing did. Rebuild, and ask the user to reload. Repeat until a round brings no new notes.
4. **Sign-off gate** on the model. Done when the user signs off, every note has a `reply`, and each hole left is a non-goal in `spec-brief.md`.

Checkpoint, with `<model>`, its page and notes among the phase's files.
