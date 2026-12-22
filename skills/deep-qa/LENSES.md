# Lenses

Each lens: what it looks for, when it runs, how, and its done-when. "Changed" means in the diff against the base.

## Rows

Every lens reports rows as `| file:line or journey step | lens | failure | fix |`, the failure a concrete input or state and what goes wrong. Report every candidate with such a scenario, verified or not, including any a lens's skill would drop as low-confidence: SKILL.md step 4 traces each row and drops what doesn't hold, but can't recover a row left out. A lens's **Bar** sets a kept row's tag, never whether a row is reported.

Calibration for what step 4 keeps:

- Kept: `| src/billing/period.ts:42 | Defects | endOfDay("2026-03-29", "Europe/Stockholm") adds 24 h to local midnight, so on the DST day it returns 01:00 on the 30th and that hour's charges land in the next period | end the period at the next local midnight minus 1 ms, computed in the zone |`
- Rejected: `| src/orders/summary.ts:88 | Defects | order.customer may be null → crash | guard it |`. Line 61 returns early when `customer` is null, and the row names no state that reaches line 88 with it null.
- Rejected: `| src/orders/summary.ts:12 | Design | rename calcTotal to computeTotal | rename |`. A naming preference that cites no documented rule, on ground the linter owns.

## Review lenses (static)

### Defects
- **Runs:** always.
- **How:** two passes, their rows pooled. A strong subagent runs the Standards axis of `code-deep-review` (`~/.claude/skills/code-deep-review/SKILL.md`) with the review pack. The bug hunt is Claude Code's built-in `/code-review`: it takes no brief and runs as a fork of this conversation, so first show `architecture.md`'s seams here (a producer–consumer mismatch is then a row), then invoke the Skill tool with `skill: "code-review"`, `args: "high <base>...HEAD"`, never `--comment` or `--fix`. Each finding it returns (`file:line`, summary, failure scenario) becomes a row. A bug fix: its test goes red with the fix reverted in a scratch worktree and green with it back; no test → `Should fix`.
- **Done when:** every changed file has been read and its rows are pooled.

### Spec
- **Runs:** a spec or acceptance criteria exist.
- **How:** a strong subagent runs the Spec axis of `code-deep-review` with the spec, the seams and the review pack: spec items missing, and scope creep beyond them.
- **Done when:** every acceptance criterion is marked met, missing or partly met, with file:line.

### Design
The strategic-programming lens: does the change leave the code simpler to change next time, or did it buy speed now with complexity later? Complexity cuts both ways: too little design, and more machinery than the problem needs.
- **Runs:** always.
- **How:** a strong subagent reads `~/.claude/skills/codebase-design/SKILL.md` and the review pack's diffs (a changed file whole only where a hunk needs its context), and looks for complexity the change adds:
  - **Too shallow:** modules whose interface is as wide as their body, information leaking across a seam (two modules knowing one format or rule), pass-through layers, special cases bolted on where a general one fits, a change that needed edits in many places to do one thing, names that hide what a thing is, and logic the repo already has. For the last, it greps the repo for each new function's key identifiers and distinctive shapes (a literal, a condition, a call sequence) and reads only the hits.
  - **Too much:** a new table, entity, event, listener or module where the repo already solves the same shape more simply (it names that precedent); state that duplicates state the repo already keeps; generality no spec item or caller uses; branches no production path reaches; and machinery a review fix added that a smaller fix would cover.
  - **Tests out of proportion:** the same behaviour pinned at more than one level, tests of wiring or logging the spec doesn't ask for, and changed test lines more than three times the changed main-code lines.
- **Bar:** `Should fix` for a duplicate of repo code (more than ~5 lines, or logic rather than boilerplate), a second or later special case of one rule where a general one fits, a new pass-through module, a new concept where the repo has a simpler precedent, and duplicated state; any other row `Should fix` at most. Each row names the shape it should take: the deeper module, the existing code to reuse, or what to delete. A test row names the tests to drop and the one that keeps the behaviour pinned. A design problem that breaks a seam in `architecture.md` is a Defects row.
- **Done when:** every new or widened interface in the diff has been judged deep enough or has a row, every new function has been grepped for a twin, every new table, entity, event and listener has been checked against a precedent, and the test-to-code ratio is stated.

### Security
- **Runs:** always.
- **How:** `/security-review` as a subagent on the `security` row of `~/.claude/skills/deep-plan/agent-models.md` over the review pack.
- **Bar:** Critical → `Blocker`; High → `Should fix`.
- **Done when:** every changed endpoint, query and input path has been checked or has a row.

## Verify lenses (running)

### Contract
- **Runs:** always.
- **How:** with `.deep-plan/contract.cmds`, one `gates.sh` call (deep-plan's SKILL.md, Contract runs), with its `coverage` and e2e gates when it has them. Without one, the checks the repo's CI runs, read from its workflow files.
- **Bar:** a red gate the change causes → `Blocker`, its log tail as the failure.
- **Done when:** the contract is green, or red with its failing gate named.

### Journeys
- **Runs:** P1 journeys exist, or the diff changes UI or an endpoint.
- **How:** when the run recipe gives a command and a ready URL per service, run the journeys through `~/.claude/skills/deep-qa/scripts/with-services.py --service <name> --cmd '<command>' --ready <url> ... -- <journey script>`, which starts what isn't running, waits until each answers and always stops what it started; else start the app with `/run`. Drive every P1 journey with headless Playwright, logging in as the repo's docs or seed data say. Wait for `networkidle` before reading or acting on a dynamic page, and screenshot or inspect the rendered DOM before choosing selectors. UI work: take the built screens with `~/.claude/skills/create-deep-pr/scripts/shots.mjs` (`--storage <state>` after logging in; it prints `SHOT <file> <w>x<h>` per screen), never read the PNGs yourself, and have a subagent on the `screenshot` row of `~/.claude/skills/deep-plan/agent-models.md` open each next to its mock and reply one line per screen: `<file> MATCHES` or `<file> OFF <difference>`.
- **Games and other non-web apps:** use the repo's journey harness when its quickstart names one (one short scenario per journey, its PASS/FAIL lines as the evidence); have it compose one contact sheet of the shots and judge the sheet, opening a single shot only where the sheet can't show the detail.
- **Bar:** a P1 journey that fails → `Blocker`; a screen off the mock → `Should fix`.
- **Done when:** every P1 journey is passed or failed at a named step.

### Accessibility
- **Runs:** the diff changes web UI (templates, components, styles).
- **How:**
  1. **Automated:** `node ~/.claude/skills/deep-qa/scripts/a11y.mjs [--storage <state>] <url>...` on every screen the change touches (WCAG 2.1 A/AA through axe-core; the header documents its lines). Behind a login, save Playwright's storage state after logging in and pass it. Run the same URLs on the base too when the screen exists there, so only violations the change adds count.
  2. **Keyboard:** drive each changed journey by keyboard alone: every control reachable by Tab in reading order, focus visible on each, Enter and Space act, Escape closes dialogs, no focus trap.
  3. **Reflow:** each changed screen at 320 px wide and at 200 % zoom loses no content or function.
- **Bar:** a new `critical` or `serious` violation, or a control unreachable by keyboard → `Blocker`; `moderate` → `Should fix`; `minor` → `Nit`. Violations also on the base go under Pre-existing.
- **Native apps:** run the repo's own accessibility checks when it has them (Android Lint's accessibility category, an iOS `performAccessibilityAudit` UI test); else `not run: no accessibility check in this repo`.
- **Done when:** every changed screen has an `A11Y` line, a keyboard pass and a reflow pass.

### Performance
- **Runs:** the diff adds or changes a database query, a migration on a large table, a loop over remote calls, or a web page's bundle.
- **How:** queries: a subagent checks each against the schema for a usable index and for N+1 access, reading the migrations for the indexes. Migrations: does it lock a large table without an online strategy. Web pages: `/web-perf` on each changed page, base vs head.
- **Bar:** an unindexed query on a large table, N+1 over a request's main list, or a blocking migration on a hot table → `Blocker`; a Lighthouse performance score down more than 10 → `Should fix`.
- **Done when:** every added query, migration and changed page has been judged or has a row.
