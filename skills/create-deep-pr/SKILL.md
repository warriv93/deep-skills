---
name: create-deep-pr
description: Take finished work to a draft pull request: branch, commit, run the checks CI would fail on, agent-review it, screenshot UI changes, push, and write the PR like the repo's recent ones. Use for /create-deep-pr, a PR that /deep-plan or /orchestrate-deep-plans asks for, or "open a PR" where no repo-specific PR skill is installed.
argument-hint: [issue link] [--ready] [--skip-tests] [notes for the description]
---

# /create-deep-pr

Take the current changes to an open GitHub PR: a draft, unless the user passes `--ready` or says it's ready for review. Push only a HEAD that passed the checks in step 4.

Before any push, also outside `/create-deep-pr`, run `~/.claude/skills/create-deep-pr/scripts/push-preview.sh [<repo>] [<remote>] [<branch>] --paths <every directory and file the task changed>` and show its output.

Never request a Copilot review (`--add-reviewer @copilot` or otherwise): this skill serves private repos without a Copilot plan. The agent review in step 4b is the PR's review before a human.

Outside Claude Code (Antigravity, Gemini): activate the `claude-tool-map` skill first and translate every tool, model and command through it.

## 1. Understand the change

- The base is `origin/HEAD` (`git symbolic-ref --short refs/remotes/origin/HEAD`). Read `git status`, the uncommitted diff and `git diff origin/HEAD...HEAD`.
- Nothing to commit and nothing ahead of the base: say so and stop.
- A PR already open for this branch (`gh pr view --json url,state`): update that one through the same steps, editing its description in step 6 instead of creating a new PR.
- Work out what changed, why, and how it's tested from the diff and this conversation. Ask only for what you can't infer. The issue or ticket link is usually the one gap: take it from the arguments or the conversation, otherwise leave its section out and say so in the report.

## 2. Branch

- On a branch made for this work: stay there.
- On the base branch or detached: `git switch -c <prefix>/<slug>`, and the uncommitted changes come along.
  - The prefix follows the repo's recent PR branches (`gh pr list --state merged --limit 10 --json headRefName`). With no clear convention, use your GitHub login (`gh api user -q .login`).
  - The slug names the behaviour change in kebab-case ASCII, at most ~40 characters.
- On a branch whose commits are by someone else: ask before committing to it.

## 3. Commit

- Stage files by name. Leave out anything that isn't the task, and list it in the report: scratch notes, `.env*`, credentials, local config. Ask when you're unsure whether an untracked file belongs.
- Match the style of `git log origin/HEAD --no-merges -10`:
  - Subject: Conventional Commits when the log uses them, otherwise a plain-English imperative sentence naming the behaviour change.
  - Body: a short prose paragraph on what was wrong or missing and what happens now, wrapped at ~72 and ending with the session's `Co-Authored-By:` line.
- Make one commit per coherent step. Tests get their own commit only when they're a separate idea. If the repo squash-merges, fewer commits are fine.
- When a git hook fails, fix its cause. `--no-verify` is off the table.

## 4. Check

Build the **CI recipe**: the commands the CI jobs that gate a PR run (`.github/workflows/*` triggered on `pull_request`, or the repo's other CI config), translated into local commands.

- Scope each command to what the branch touched wherever the tooling allows: affected packages, changed modules, the tests of the classes the branch changed.
- With no CI config, use the project's own scripts (`package.json`, `Makefile`, `justfile`, `pyproject.toml`, `pom.xml`) for lint, types, build and tests.
- Leave out jobs that need secrets or deploy infrastructure, and name them in the PR's Tests section.

Run the recipe against the committed HEAD with a clean tree. Run long checks in the background and tell the user. The step is done when the run is green.

**Green** means every check that ran passed and nothing CI will run was skipped locally. It is the bar this run's push yes waits on (the user's `CLAUDE.md`), so a `--skip-tests` run is not green: push it only on the user's explicit yes.

- On a failure, fix the cause. Commit the fix, amending when it belongs to the same step, and re-run until green.
- If a failure isn't caused by the branch (the base branch is broken, say), stop and tell the user. Push past it only with their say-so, and note it under "Not in this PR".
- Pass `--skip-tests` only when the user asks for it, and say so in the PR's Tests section.
- Once green, confirm the branch still merges cleanly with `git merge-tree --write-tree origin/HEAD HEAD`. On conflicts, tell the user. Rebasing is their call.

## 4b. Agent review

A reviewer with fresh context reads the whole diff before it leaves the machine. A review of this same HEAD earlier in the session counts. Spawn one subagent on the `review` row of `~/.claude/skills/deep-plan/agent-models.md` with this brief, in order:

1. `You review a branch before its PR. The diff and the repo are your only context. Defects: trace each changed branch, boundary and error path to a concrete failing input. Design: logic the repo already has (grep the repo for each new function's key identifiers and distinctive shapes, a literal, a condition, a call sequence, and read only the hits), a second or later special case of one rule where a general one fits, a new pass-through module whose interface is as wide as its body. Read targeted: Grep first, then Read with offset/limit. Tag each finding with the tags in the Tags line of ~/.claude/skills/deep-qa/SKILL.md, written blocker, should-fix and nit; should-fix also covers a reachable bug away from the seams, a duplicate of more than ~5 lines or of logic, a bolted-on special case and a pass-through module. A finding to keep: should-fix src/billing/period.ts:42 endOfDay("2026-03-29", "Europe/Stockholm") adds 24 h to local midnight, so on the DST day it returns 01:00 on the 30th -> end at the next local midnight minus 1 ms. Findings to leave out: "may be null -> crash" where an earlier guard returns on null and no state reaches the line with it null; a naming preference that cites no documented rule, on ground a linter owns. Reply in at most 12 lines, NO_PREAMBLE, one per finding: <tag> <file:line> <failure> -> <fix>; or NONE.`
2. What changed and why, from step 1.
3. The repo root, the base sha (`git merge-base origin/HEAD HEAD`) and `git diff --stat origin/HEAD...HEAD`.

Open each finding at its file:line and keep those whose failure you can trace. Fix every kept blocker and should-fix as step 3 commits, then re-run step 4. A should-fix you decline goes under Review notes with its reason; nits go in the report.

Done when no kept blocker is open, every kept should-fix is fixed or declined in Review notes, and step 4 is green on the new HEAD.

## 5. Screenshots

Run this step when the branch changes what a user sees (templates, styles, components, pages or UI copy; tests and stories don't count) and the user hasn't opted out. Follow [`phase-screenshots.md`](phase-screenshots.md): get the app running, capture each changed screen with Playwright, and post the images. The step is done when every changed screen has a screenshot that shows the change, or the report says why one couldn't be taken. Screenshot trouble never holds up the PR.

**Domain stories** (Egon.io `<Title>.egn.svg` files) get posted the same way, whether or not the UI changed. Take their folder from the arguments or the conversation, else from the run dir `.deep-plan/` of an `/orchestrate-deep-plans` run: in `podium/podium.json`, the milestone this PR is for (named in the conversation, else `active.milestone`), its or its epic's `domainStories.stories[].path`, relative to `.deep-plan/`. Otherwise there are none; skip without searching the disk. Render each with `node ~/.claude/skills/create-deep-pr/scripts/render-svg.mjs <svg> <scratchpad>/domain-story-<kebab title>.png`, since GitHub won't show the embedded SVG, and pass the PNGs to `post-screenshots.sh`. Before posting, compare each story with the final design (spec, decisions in the conversation). Done when every story is posted, and each one a later decision changed is named with what changed.

## 5b. Flow

The **flow** is the path the change runs through, drawn as a domain story: who does what with which work object, from its trigger to its outcome, through each service, store and external system on the way. A Before picture above an After picture lets the reviewer see at a glance what the change does to the data.

Draw it when the branch changes that path: a request or response, an event, a read or write, a call that appears or goes away, a decision a service makes. Skip it for a refactor, formatting, styles, tests or docs alone, and when `~/.claude/skills/deep-domain-storytelling/` is missing, a separately installed skill (the report says so).

1. **Read** the path at the base (`git show origin/HEAD:<file>`) and at HEAD, and write `Before.story.json` and `After.story.json` into `<scratchpad>/flow/` by that skill's `references/spec.md`. Title them `<flow> - Before` and `<flow> - After`, with the descriptions `Read from the code on <base branch>.` and `Read from the code on this branch.`, at most 7 sentences each. After repeats Before's actors, work objects and verbs wherever a step is unchanged, and marks each added or altered sentence `"changed": true`. A path the branch creates gets After alone; one it removes gets Before alone.
2. **Pin** both left to right. Number the actors in the order After's path first reaches them (Before's actors that After drops go where they stood) and pin actor `k` at `[2k, 0]` in both stories, so a shared actor stands in the same column in each. Pin each work object in the column between its two actors: row `-1` when its sentence runs rightwards, `1` when it runs back, `-2` or `2` for a second object in the same slot. An object with no receiving actor goes at its actor's column plus one, row `-1`.
3. **Render**: `python3 ~/.claude/skills/deep-domain-storytelling/scripts/story2egn.py --text-scale 1.6 --pin-step 200x170 --out-dir <scratchpad>/flow <specs>`, then each `.egn.svg` through `render-svg.mjs` to `flow-before.png` and `flow-after.png`. Act on every warning as that skill's "When the generator complains" says, and look at both PNGs.
4. **Post** the PNGs and the two `.egn.svg` files with `post-screenshots.sh`.

Done when the posted pictures rendered without a warning, each numbered sentence can be followed with no text under an arrow, every `changed` sentence matches a hunk of the diff, and every hunk that changes behaviour on the path has a `changed` sentence.

**Infra.** Run this when the diff touches workflow, deploy, manifest, skaffold or Dockerfile files and `~/.claude/skills/infra-parse/` exists. Without that skill, skip it and say so in the report, as for `deep-domain-storytelling`.

1. Run `~/.claude/skills/infra-parse/scripts/infra-parse <repo> --base origin/HEAD --emit changed`, with the `--vars` patterns its SKILL.md describes when the repo's manifests carry `{{KEY}}` placeholders. `NO-FLOW-CHANGE` ends the step.
2. On `FLOW-CHANGED`, run the same command with `--emit mermaid` and again with `--emit schedule`. Under `## Flow`, below the domain-story pair when step 1 drew one, put one line naming what the `FLOW-CHANGED` lines changed (triggers, jobs, stages, Targets, schedules), the `--emit mermaid` output as printed, then the schedule table under its After when it isn't empty. Post nothing and render no images: GitHub draws the Mermaid.

Done when the Before and After diagrams each parse, every `FLOW-CHANGED` line appears as a changed, added or removed node or edge in them, and no node is narrower than 90 px at GitHub's 830 px column. `--emit mermaid` already fits its diagrams to that width, so fix a failure by re-running it, never by editing the diagrams.

## 6. Push and open the PR

Run `push-preview.sh <repo-root> origin <branch> --paths <every directory and file this task changed>` and show its output: the target, each commit, the file count and any suspicious file. Done when it exited 0 with no `SUSPICIOUS` line and no `FLAG` on a commit; otherwise stop and put the lines to the user (exit 2 means the remote has commits the branch lacks, so rebasing or merging is their call).

```bash
git push -u origin <branch>
gh pr create --draft --base <base-branch> --head <branch> --title "<title>" --body-file <file>
```

Drop `--draft` when the user passed `--ready` or said the PR is ready. For an existing PR, run `gh pr edit <number> --body-file <file>` after the push.

The Start here links need the PR's number, so a new PR gets its body in two passes: create it with the rest, then add the links and run `gh pr edit <number> --body-file <file>`.

**Title**: the same kind of sentence as the commit subject.

**Body**: write it to a file in the scratchpad. It's an **inverted pyramid**: a reviewer who stops after any section has read the most important part. Shape it like the repo's recent merged PRs: run `~/.claude/skills/create-deep-pr/scripts/pr-style.sh <repo-root>`, which prints their sections, checklist and link habits and one example body, and don't fetch PRs by hand. Size it to the diff: a one-line fix gets a few lines, and a cross-cutting change gets the full set. A flow from step 5b goes in whatever shape the repo uses, as `## Flow` right after the opening what. Write in plain, specific prose. If the repo has no merged PRs to copy, use these sections, in this order, and only the ones that earn their place:

- `## What`: the behaviour change in user terms, in 1-3 sentences, ending on `**Risk: low | medium | high**: <one-line reason>`. Put `## Why` first when the reason isn't obvious from the what.
- `## Flow`: from step 5b, the story pair first, the infra pair under it.
  - The story pair: one line naming the step numbers After adds, changes or drops, and that the stories were read from the code. Then `**Before**` over its image and `**After**` over its image, each as `<img src="<url from its image line>" width="<w>%">`: the wider PNG at 100% and the other at its pixel width over the wider's, so both draw at one scale. End on a line linking the two `.egn.svg` files (their image lines without the `!`), which open in egon.io.
  - The infra pair, from 5b's Infra: its change line, the Mermaid as printed, and the schedule table.
- `## Issue`: the issue or ticket link on its own line.
- `## Domain stories`: the process the change serves, from step 5. Per story a bold title line and its image. Under the heading, one line per story a later decision outdated, naming what changed. When the sources are committed (`git ls-files` lists them) or otherwise on GitHub, link their folder, noting the `.egn.svg` files open in egon.io.
- `## Start here`: 3-7 links to the lines that carry the change (the behaviour change itself, and each seam: an endpoint, a schema change, a flag, a function or component other code uses), ranked by how much a mistake there would hurt, each `[<file>:<line>](<link>): <what it does>`. Make the links with `~/.claude/skills/create-deep-pr/scripts/deep-links.sh <owner/repo> <number> <path:line>...`. Skip it for a diff a reviewer reads in one screen.
- `## Screenshots`: the image lines from step 5, each under a caption saying what it shows and how to reach it (URL, user, flag or data).
- `## Check by hand`: a `- [ ]` list of what only a person can settle, each naming its screen, role, endpoint or table: changed screens and the pages sharing their components, access for a role that should and one that shouldn't, both states of a flag, schema changes against production data and the rolling deploy, API changes against older clients.
- `## Review notes`: what a reviewer might trip over, what was deliberately left undone and the alternative you considered, known gaps and follow-ups.
- `## Changes`: the rest of the files, grouped by role (wiring, tests, mechanical), one line per group. Name classes and functions in backticks and describe the effect.
- `## Tests`: the tests added or changed and what each one pins, whether they were falsified (change reverted, tests fail), the step 4 checks that actually ran and passed, and any manual verification the user did.
- `## Not in this PR`: related things you noticed and left out.

End the body with the session's PR attribution line.

## 7. Report

End with the PR link on its own line so it's clickable. Follow it with 2-3 lines covering:

- the branch, and whether the PR is a draft or ready
- the checks that ran
- the agent review: findings fixed and declined, and the open nits
- whether screenshots, the flow and domain stories were posted, or why not
- who to ask for review: the most frequent recent author of the files carrying the change besides the user (`git shortlog -sn --since=1.year -- <files>`), which also covers a change that builds on code the user doesn't know well
- files left out of the commit
