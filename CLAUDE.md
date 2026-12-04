# deep-skills

## Writing or editing a skill

Every change to a file under `skills/` — a new skill, a phase file, a description — follows **writing-for-agents**. Load it before the first edit:

- installed → invoke the `writing-for-agents` skill;
- otherwise → read it from GitHub: `SKILL.md` and `SKILL-MECHANICS.md` under `skills/productivity/writing-for-agents` in `mattpocock/skills` (`gh api repos/mattpocock/skills/contents/<path> --jq .content | base64 -d`).

Done when every changed line has passed its pruning checks (single source of truth, relevance, no-ops) and every step ends on a checkable completion criterion.

## Repo conventions

- A skill is a folder: `skills/<name>/SKILL.md` (frontmatter with `name`, `description`, `argument-hint`) plus sibling `phase-*.md` files reached through relative links. `install.sh` symlinks each folder into `~/.claude/skills/`.
- A skill's name carries `deep` (`deep-plan`, `deep-app-plan`, `orchestrate-deep-plans`, `create-deep-pr`), so it never shares a name with the author's team skills in `~/gitrepos/ai-tools/simon`. Several of those are overlays that read this repo's skills through `~/.claude/skills/<name>/<file>`: renaming or removing a file another skill could name is a breaking change, so say so in the commit.
- Eight skills here are that team repo's core: `orchestrate-deep-plans`, `deep-plan`, `deep-qa`, `create-deep-pr`, `code-deep-review`, `deep-garden`, `deep-improve`, `infra-parse`. It carries them as a read-only copy pinned to one commit and refreshed by its own sync script, so a push here reaches the team only after that repo syncs (its `simon/CLAUDE.md`, Changing an overlay or its core). Name the change in the commit subject: the sync commit there quotes it.
- `SKILL.md` holds what every run needs; material only one phase needs goes in that phase's file.
- Shared rules live once in `SKILL.md` under a leading word (_ledger_, _checkpoint_, _contract_, _subagent protocol_); phase files use the word and leave the definition where it is.
- `/deep-plan`, `/deep-app-plan` and `/orchestrate-deep-plans` share `.deep-plan/`: `project.md` belongs to `/deep-app-plan`; `podium/` and `domain-stories/` to `/orchestrate-deep-plans`; every other file to `/deep-plan`.
- The agent can't run slash commands like `/clear` or `/compact`. A context reset is a fresh background `Agent` subagent that resumes from the ledger (deep-plan's SKILL.md, Context reset).
- Skills also run in Antigravity. Keep writing them in Claude Code terms; when a skill starts using a new tool, model or command, add its row to `gemini/claude-tool-map/SKILL.md`, the one place the translation lives.
- After a skill change, update the skill table and Dependencies section in `README.md`.
