# /create-deep-pr

Takes finished work in any GitHub repo to a draft pull request: branched, committed, checked the way CI would check it, with screenshots of changed screens and a body written like the repo's recent PRs. Use it to open a PR by hand, or when `/deep-plan` or `/orchestrate-deep-plans` asks for one.

## What it does

- Reads the repo's conventions instead of assuming them: the branch prefix from recent merged PR branches (your GitHub login when there's no clear pattern), the commit style from `git log`, and the base from `origin/HEAD`.
- Branches off when you're on the base branch, stages files by name and leaves scratch notes, `.env*` and local config out of the commit (listed in the report). It asks before committing to a branch whose commits are someone else's.
- Builds a CI recipe from the workflows that gate a PR (or the project's own scripts when there's no CI config), scoped to what the branch touched, and fixes failures until every job passes. A failure the branch didn't cause stops it and asks you.
- Has one fresh-context agent review the whole diff for defects and design (logic the repo already has, bolted-on special cases, pass-through modules), and fixes its blockers and should-fixes before the push.
- For UI changes, boots the app (an instance already running counts only if it serves this checkout and started after HEAD), screenshots each changed screen with Playwright, with before and after shots when the app starts fast, and posts them to a `pr-screenshots` orphan branch.
- Renders the change's Egon.io domain stories (named by you, or an `/orchestrate-deep-plans` milestone's) to PNGs and posts them the same way, under a Domain stories section that names any story a later decision outdated.
- When the branch changes how data moves (a request, an event, a read or write, a call), draws the path before and after as two Egon.io domain stories read from the code, laid out left to right with the changed steps in green, and puts them under a Flow section right after the opening what. Needs the separately installed `deep-domain-storytelling` skill; without it the step is skipped.
- Writes the body as an inverted pyramid shaped like 3-5 of the repo's recent merged PRs, with deep links into the diff for the lines that carry the change. Updates the PR instead when one is already open for the branch.
- Ends with the PR link, the checks that ran and the files left out. It never requests a Copilot review.

What leaves the machine: the branch, the `pr-screenshots` branch, and the PR. The skill pushes on its own once the checks are green, so invoking it is the go-ahead. Rebasing on a conflict, and pushing past a failure the branch didn't cause, wait for you.

## Use

```
/create-deep-pr [issue link] [--ready] [--skip-tests] [notes for the description]
```

- `--ready` opens the PR ready for review instead of as a draft.
- `--skip-tests` skips the checks, only when you ask for it, and the PR's Tests section says so.
- Without an issue link the Issue section is left out and the report says so.

## Install

```sh
./install.sh
```

Run it from the repo root; it symlinks every skill into `~/.claude/skills/`. Keep the folder name `create-deep-pr`, since `SKILL.md` calls `~/.claude/skills/create-deep-pr/scripts/deep-links.sh`.

Also needs:

- `git` and `gh`, logged in with push access to the repo.
- The headless `playwright` MCP server (`mcp__playwright__*`) for screenshots, or the repo's own Playwright/e2e setup, which the skill uses when it has one.
- `infra-parse` (this repo), optional: when the diff changes workflow, deploy, skaffold or Dockerfile files and the path to PROD changes, its Mermaid before and after diagrams and schedule table go under `## Flow`, below the domain stories. Without it that part is skipped and the report says so.
- `/run` or a project skill that launches the app, when present; otherwise the run recipe comes from the README, `docs/`, launch configs and `package.json` scripts.

## Scripts

- `scripts/post-screenshots.sh <repo-dir> <png>...` commits the PNGs to `pr-screenshots` under the branch's name through a throwaway index, so the working tree, index and HEAD stay untouched, and prints one markdown image line per file, pinned to that commit.
- `scripts/push-preview.sh [<repo>] [<remote>] [<branch>] [--paths <dirs>]` prints what a push would send: the target (new or existing), each commit with flags for an old author date, another author or files outside `--paths`, the file totals and suspicious files (`.env*`, keys, `node_modules`, `.DS_Store`, large files, secret-like lines). It exits 2 when the remote has commits the branch lacks.
- `scripts/deep-links.sh <owner/repo> <pr-number> <path[:line[:L]]>...` prints a link into the PR's diff for each path and line.
- `scripts/render-svg.mjs <svg> <png>` renders an SVG, such as an Egon.io `.egn.svg` domain story, to a PNG at 2x on white and prints `RENDERED <png> <w>x<h>` or `RENDER_FAILED <svg> <reason>`. It installs Playwright into `~/.cache/axe-playwright` on first use.

`tests/run.sh` checks `push-preview.sh` against a throwaway repo with a local bare remote, and `render-svg.mjs` on a small SVG.

Outside Claude Code (Antigravity, Gemini) the skill loads `claude-tool-map` first, which `install.sh` links when `~/.gemini/config/` exists.
