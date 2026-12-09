# deep-skills

These skills extend [podium-dashboard](https://github.com/warriv93/podium-dashboard).

[Claude Code](https://claude.com/claude-code) skills for planning and building features and apps: `/deep-plan`, `/orchestrate-deep-plans`, `/deep-app-plan`, `/deep-qa`, `/create-deep-pr`, `/deep-improve`, `/deep-garden`, `/code-deep-review` and `/discuss`.

## Quick start

To run `/orchestrate-deep-plans`:

1. Have [Claude Code](https://claude.com/claude-code), `python3`, `git`, `curl` and `gh` (logged in) on your PATH, and a git repo whose `origin` you can write to.
2. Install the Podium: `pip3 install --user git+https://github.com/warriv93/podium-dashboard`. Check `podium` runs.
3. Install the skills: `git clone https://github.com/warriv93/deep-skills.git && cd deep-skills && ./install.sh`, then start a fresh Claude Code session.
4. In your repo, run `claude`, then `/orchestrate-deep-plans <feature description>`. The Podium opens on localhost.

`/deep-plan`, which it calls, uses the other skills listed under Dependencies when they're installed and works without them.

## Skills

| Skill | What it does |
| --- | --- |
| [`/deep-plan`](skills/deep-plan/README.md) | Builds one feature into an existing codebase: recon, **grill** to lock the spec, a throwaway clickable **mock** for UI work, deep-modular architecture ending on an **event model** you comment on slice by slice until you sign off, SDD+TDD slices that each build one model slice (one commit per green slice), two code-review gates, a looping verification + security gate, and a human-in-the-loop debrief. Phase instructions load on demand. |
| [`/orchestrate-deep-plans`](skills/orchestrate-deep-plans/README.md) | Plans a feature or product as **epics** of **milestones** through `/deep-plan` (or adopts a project already planned with it), breaks the active milestone into **stories** with explicit dependencies, and builds them in parallel, one agent per story in its own worktree (Paseo, or Claude subagents), merging each back under the contract. Each new epic first settles its epic-wide questions with you, then is cut into milestones a user can notice, with one sign-off on the cut before any is planned. A live localhost dashboard, the **Podium**, shows the pipeline, an epic map, a milestone map per epic that drills into each milestone's story map, progress, quality and activity, and lets you plan a milestone, assign stories, build them all, or draw an epic as domain stories (the Domain story button needs the `deep-domain-storytelling` skill installed separately; optional). It knows your working hours (or the Podium's Available/Away toggle): while you're away it keeps going, decides what it would have asked you, and puts those decisions to you when you're back. The run state syncs through git, apart from the code, merging rather than overwriting, so the run carries on from another machine and two people can share it, each building the milestones they claimed. The Podium and its `podium` command come from the [podium-dashboard](https://github.com/warriv93/podium-dashboard) tool; this skill adds its orchestration verbs as an extension. |
| [`/deep-app-plan`](skills/deep-app-plan/README.md) | Builds a whole app from nothing: product frame, one-way platform decisions, scaffold + CI, an M0 walking skeleton live in prod, then each milestone through `/deep-plan`, ending on a launch-readiness checklist. |
| [`/deep-qa`](skills/deep-qa/README.md) | QAs a change through **lenses** picked by what the diff touches: defects (the built-in `/code-review`, `/code-deep-review`) and spec (`/code-deep-review`), design (strategic programming both ways: shallow modules, leaking information, bolted-on special cases and logic the repo already has, but also machinery the problem didn't need, duplicated state, and tests out of proportion to the code), security, the contract, P1 journeys in the real app (starting the services they need and always stopping them), accessibility (axe-core, keyboard, reflow) and performance. Writes one findings file with a verdict, `pass`, `fixable` or `blocked`, and fixes nothing: the caller does. |
| [`/create-deep-pr`](skills/create-deep-pr/README.md) | Takes finished work to a **draft** PR (`--ready` for a ready one): branch named like the repo's recent ones, commits in its style, runs the checks its CI would fail on, has a fresh-context agent review the diff for defects and design, previews the push (commits, files, suspicious files) before it goes, screenshots UI changes with Playwright and posts them through a `pr-screenshots` orphan branch, draws the change's flow before and after as domain stories, renders the change's domain stories to PNGs and posts them the same way, and writes the body like the repo's recent merged PRs. |
| [`/deep-improve`](skills/deep-improve/SKILL.md) | The weekly improvement pass over the **findings** orchestrator runs record: picks the open ones that recur (≥2 runs, or high severity), has a subagent draft each fix in its own worktree on `improve/<key>`, runs the repo's tests, re-measures last week's token fixes (no drop → a drafted revert), and writes a numbered report in `~/.podium/improve/` with each push preview. `/deep-improve approve <n…>` or `reject <n…>` then pushes, after your yes per push, or records the finding as won't fix. Never pushes on its own. |
| [`/deep-garden`](skills/deep-garden/SKILL.md) | The monthly gardening pass over the product codebases your runs build: per repo, ranks **hotspots** (90-day churn × size), runs a duplication scan (jscpd or PMD CPD when installed), has a subagent survey the hotspots for deepening refactors through `improve-codebase-architecture`, drafts the best few (`cap` per repo) as structural `garden/<slug>` branches in worktrees with tests green, and writes a numbered report in `~/.podium/garden/`. `/deep-garden approve <n…>` previews each push and asks (a team repo gets `/create-deep-pr` instead); `reject <n…>` records the candidate in the repo's `.deep-plan/garden-rejected.md` so it's never proposed again. Never pushes on its own. Repos whose milestones keep failing the design lens (the orchestrators' `design-<repo>` findings) go first. |
| [`/code-deep-review`](skills/code-deep-review/SKILL.md) | Reviews the changes since a fixed point on two axes in parallel subagents, Standards (the repo's documented standards plus a Fowler smell baseline) and Spec (the originating issue or spec), reported side by side. A copy of Matt Pocock's `code-review` from [mattpocock/skills](https://github.com/mattpocock/skills), renamed so it doesn't shadow Claude Code's built-in `/code-review`; MIT, its license in the skill's folder. |
| [`infra-parse`](skills/infra-parse/SKILL.md) | A library skill other skills call (hidden from the `/` menu): reads a repo's delivery YAML (GitHub Actions workflows and composite actions, Cloud Deploy pipelines, Targets, Automations and DeployPolicies, skaffold profiles, Kubernetes manifests, Dockerfiles, schedules) into a graph of how it reaches PROD, diffs it against a base ref, and prints whether the flow changed, the path to PROD as Mermaid, a schedule table, or a card JSON. Never calls a cloud CLI. |
| [`/discuss`](skills/discuss/SKILL.md) | A whiteboard session about a topic: grounded points, a recommendation with its tradeoffs, sketches under `/tmp`, and nothing built. Ends on a decision record of what was settled and what's still open. |

## Layout

Each skill is a folder: `skills/<name>/SKILL.md` is the entry point (frontmatter + phase router) and the sibling `phase-*.md` files are read only when the agent enters that phase. Links between them are relative, so the folder works wherever it is linked from.

## Install (symlink — live editing)

```bash
git clone https://github.com/warriv93/deep-skills.git
cd deep-skills
./install.sh
```

`install.sh` symlinks every `skills/<name>/` folder to `~/.claude/skills/<name>` (idempotent). Edits in the repo are live immediately. A name that already exists there and points elsewhere is kept, so a machine-specific skill of the same name wins.

**Antigravity / Gemini:** if `~/.gemini/config/` exists, `install.sh` also links the skills into `~/.gemini/config/skills/`, together with [`claude-tool-map`](gemini/claude-tool-map/SKILL.md), which translates the Claude Code tools, model tiers and slash commands the skills mention into their Antigravity equivalents. Each skill tells a non-Claude agent to load it first.

## Editing

- **Body or phase-file change** → picked up the next time the skill runs.
- **New skill, or a changed `description:`** → start a fresh Claude Code session so it's re-discovered.

Skill writing follows the [`writing-for-agents`](https://github.com/mattpocock/skills/tree/main/skills/productivity/writing-for-agents) reference; [CLAUDE.md](CLAUDE.md) tells Claude to load it and lists this repo's conventions.

## Creating a new skill

1. Create `skills/<name>/SKILL.md`:

   ```markdown
   ---
   name: <name>
   description: <What it does, leading word first>. Use for "/<name>", <each distinct trigger>.
   argument-hint: <what to type after the command>
   ---

   # /<name>

   <steps, each ending on a completion criterion>
   ```

   For a skill only you fire by hand, add `disable-model-invocation: true` and make the description a one-line human summary; it then costs no context.

2. `./install.sh`, restart the session, type `/<name>`.

## Dependencies

- **`/deep-plan`** calls `/deep-qa` for its gates. It also uses these when present: spec-kit's `/speckit.*` commands in the target repo (else inline steps), `/wayfinder`, `/grill-with-docs`, `/research`, `/prototype`, `frontend-design`, `dataviz`, `/codebase-design`, `/setup-pre-commit`, `git-guardrails-claude-code`, `/tdd`, `/security-review`, `/run`, `/diagnosing-bugs`, and `/create-deep-pr` when the user asks for a PR. Its `dup` gate runs jscpd 5.2 or later through `npx`, so it needs `node`.
- **`/orchestrate-deep-plans`** calls `/deep-plan` and follows its subagent protocol (`skills/deep-plan/subagent-protocol.md`), and dispatches through Paseo's MCP tools when present (`Agent` subagents otherwise). Its Podium is the `podium` command of [podium-dashboard](https://github.com/warriv93/podium-dashboard) (`pip3 install --user git+https://github.com/warriv93/podium-dashboard`), which needs only `python3`; its run state syncs to `refs/heads/podium-run/<repo>` on origin, so `origin` needs write access; a milestone's retro pushes findings to your findings remote (`"findings"` in `~/.podium/improve.json`; without one findings stay local), so that needs write access too. Its domain-story button calls `deep-domain-storytelling`, which is optional and installed separately.
- **`/deep-app-plan`** calls `/deep-plan`, plus `/grilling`, `/domain-modeling`, `/writing-for-agents` and `/security-review`.
- **`/deep-qa`** calls Claude Code's built-in `/code-review`, `/code-deep-review` (this repo) and `/security-review`, takes screenshots with `/create-deep-pr`'s `shots.mjs`, and uses `/codebase-design`, `/run` and `/web-perf` when present. Its `with-services.py`, which starts and stops the services a journey needs, needs Python 3. Its accessibility script needs `node`; it installs Playwright and `@axe-core/playwright` into `~/.cache/axe-playwright` on first run.
- **`/deep-improve`** needs the `podium` command of [podium-dashboard](https://github.com/warriv93/podium-dashboard) with its `findings` and `tokens` verbs, read access to your findings remotes (the `"findings"` list in `~/.podium/improve.json`; without one it has nothing to read) and write access to the repos it fixes, plus `python3`. It previews pushes with `/create-deep-pr`'s `scripts/push-preview.sh` and follows `writing-for-agents` for skill fixes. A weekly Paseo schedule running `/deep-improve` is optional; any scheduler that starts a Claude Code session works.
- **`/deep-garden`** needs `git` and `python3`, and `/deep-improve`'s `scripts/improve.py` beside it (same repo). It surveys through Matt Pocock's `improve-codebase-architecture` and `codebase-design` when installed (in `~/.agents/skills/`), scans for duplication with `jscpd` (`npm i -g jscpd`) or PMD's `pmd cpd` when either is on PATH, reads `design-<repo>` findings through `podium findings` when podium-dashboard is installed, and previews pushes with `/create-deep-pr`'s `scripts/push-preview.sh`. A monthly Paseo schedule running `/deep-garden` is optional.
- **`infra-parse`** needs `python3` 3.9+ and `git`; it carries a pure-Python PyYAML 6.0.2 in `vendor/` (MIT, `vendor/LICENSE.PyYAML`).
- **`/create-deep-pr`** takes its review tags from `/deep-qa`'s SKILL.md and needs `gh`, logged in. Screenshots use the Playwright MCP tools when present. Rendering domain stories needs `node`; `scripts/render-svg.mjs` installs Playwright into `~/.cache/axe-playwright` on first use. Drawing the flow needs `deep-domain-storytelling`, which is optional and installed separately. Drawing a changed delivery flow uses `infra-parse` (this repo) when it is installed.
