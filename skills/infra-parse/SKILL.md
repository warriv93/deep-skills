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
- `<repo>` must be a directory; in a git repo, only the files git would track are read (ignored files and symlinks are skipped).
- `--base <ref>` reads the base side at `git merge-base <ref> HEAD` into a temp dir, export-ignored files included, leaving the worktree untouched. A ref that names no commit exits 2. Without `--base`, every element is `same`.
- `--vars <pattern>`, repeatable: a path pattern whose `key=value` lines resolve `{{KEY}}` placeholders in Kubernetes manifests, per skaffold profile. Two fields:
  - `{app}`: the folder above the skaffold config's folder (`apps/web` for `apps/web/kubernetes/skaffold.yaml`); a pattern without it applies to every manifest;
  - `{profile}`: a skaffold profile name.

  `{app}/env/{profile}.env` resolves `apps/web/kubernetes/*.yaml` for profile `prod` from `apps/web/env/prod.env`. A key no file sets stays as `{{KEY}}`; an object whose name keeps one is external.

## Outputs

| `--emit` | Prints |
| --- | --- |
| `changed` | One `FLOW-CHANGED <kind> <id>` line per change to the flow, `kind` one of `trigger`, `job-graph`, `stage`, `target`, `schedule`; or `NO-FLOW-CHANGE`. Exit 0 either way. A step rename or a `run:` edit alone is no flow change. |
| `mermaid` | The Markdown for a PR's `## Flow`: the path to PROD as Mermaid, Before and After, one set per changed pipeline folder or changed workflow that releases nothing; a side with no path prints `_Nothing on the path to PROD._`. Without `--base`, the whole current flow once, with no Before/After headings. |
| `schedule` | A Markdown table of when PROD changes: cron triggers, timed promotions, rollout windows. Empty when no rule exists. |
| `card` | JSON with `views` (`flow`, one `workflow:<file>` per changed workflow, `topology`, each with `lanes`, `nodes` and `edges`; a node on one side only has `in` `before` or `after`, a changed one `mod` and its `changes`, and a node the diff touches an `excerpt` as `<path> <from>-<to> [L]`), `path` (the flow's steps `b`efore and `a`fter, each titled as it was on that side), `schedule` (`zone`, the raw `rules`, and per side present a `before`/`after` sheet of `rows` and `notes` in that zone, `before` only with `--base`), `holes` (review questions found by rule, among them `shared_cluster`: Targets of different apps on one cluster), and, without `--base`, `apps` (`id`, `title` and the `nodes` each app owns). |

Ids are stable across sides: `workflow:<file>`, `workflow:<file>/<job>`, `trigger:<file>/<event>`, `pipeline:<name>/stage<n>`, `target:<name>`, `automation:<name>`, `policy:<name>`, `k8s:<kind>/<namespace>/<name>`.
