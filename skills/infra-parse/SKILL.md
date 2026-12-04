---
name: infra-parse
description: Read a repo's delivery YAML (GitHub Actions, Cloud Deploy, skaffold, Kubernetes, Dockerfiles, schedules) into a graph of how it reaches PROD, optionally diffed against a base ref, and print whether the flow changed, a Mermaid path to PROD, a schedule table, or a card JSON. Use when another skill needs to know or draw how a branch changes delivery.
argument-hint: <repo> [--base <ref>] [--vars <pattern>]... --emit changed|mermaid|schedule|card
user-invocable: false
---

# infra-parse

```
~/.claude/skills/infra-parse/scripts/infra-parse <repo> [--base <ref>] [--vars <pattern>]... --emit changed|mermaid|schedule|card
```

Needs only `python3` (3.9+) and `git`; YAML comes from the PyYAML copy in `vendor/`. It reads files and never calls a cloud CLI, so anything that lives only in the cloud (a Target or cluster defined elsewhere, a manifest generated in CI) shows as an external node.

- `<repo>` is the head side, read as it is on disk.
- `--base <ref>` reads the base side from `git archive <ref>` into a temp dir, leaving the worktree untouched. Without it, every element is `same`.
- `--vars <pattern>`, repeatable: a path pattern whose `key=value` lines resolve `{{KEY}}` placeholders in Kubernetes manifests, per skaffold profile. Two fields:
  - `{app}`: the folder above the skaffold config's folder (`apps/web` for `apps/web/kubernetes/skaffold.yaml`);
  - `{profile}`: a skaffold profile name.

  `{app}/conf/{profile}/deploy.properties` resolves `apps/web/kubernetes/*.yaml` for profile `prod` from `apps/web/conf/prod/deploy.properties`. A key no file sets stays as `{{KEY}}`; an object whose name keeps one is external.

## Outputs

| `--emit` | Prints |
| --- | --- |
| `changed` | One `FLOW-CHANGED <kind> <id>` line per change to the flow, `kind` one of `trigger`, `job-graph`, `stage`, `target`, `schedule`; or `NO-FLOW-CHANGE`. Exit 0 either way. A step rename or a `run:` edit alone is no flow change. |
| `mermaid` | The Markdown for a PR's `## Flow`: the path to PROD as Mermaid, Before and After. |
| `schedule` | A Markdown table of when PROD changes: cron triggers, timed promotions, rollout windows. Empty when no rule exists. |
| `card` | JSON with `views` (`flow`, one `workflow:<file>` per changed workflow, `topology`, each with `lanes`, `nodes` and `edges`; a node on one side only has `in` `before` or `after`, a changed one `mod` and its `changes`, and a node the diff touches an `excerpt` as `<path> <from>-<to> [L]`), `path` (the flow's steps `b`efore and `a`fter), `schedule` (time rules), `holes` (review questions found by rule), and `apps` when there is no `--base`. |

Ids are stable across sides: `workflow:<file>`, `workflow:<file>/<job>`, `trigger:<file>/<event>`, `pipeline:<name>/stage<n>`, `target:<name>`, `automation:<name>`, `policy:<name>`, `k8s:<kind>/<namespace>/<name>`.
