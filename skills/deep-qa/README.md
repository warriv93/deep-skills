# /deep-qa

QAs a change and writes one findings file with a verdict: `pass`, `fixable` or `blocked`. It fixes nothing; the caller does (deep-plan's fix loop, or orchestrate-deep-plans' fix stories).

## What it checks

Review lenses (`review` mode): defects through Claude Code's built-in `/code-review` and `code-deep-review`'s Standards axis, spec through its Spec axis, design (strategic programming: shallow modules, leaking information, bolted-on special cases, logic the repo already has) and security. Verify lenses (`verify` mode): the contract, P1 journeys in the real app, accessibility (axe-core, keyboard, reflow) and performance (indexes, N+1, blocking migrations, Lighthouse). `full` runs both. Each lens's trigger and bar are in `LENSES.md`.

## Use

```
/deep-qa [review | verify | full] [base ref]
```

deep-plan calls it at its Phase 3 gate (`review`), Phase 4 (`verify`) and the second review gate.

## Starting services

`scripts/with-services.py` (Python 3, stdlib only) starts the services a journey needs, waits until each answers, runs a command and always stops what it started, process groups and Docker containers included. A service already answering is reused and left running.

```
scripts/with-services.py [--state DIR] SERVICE... -- CMD [ARG...]   # up, CMD, always down; exits with CMD's code
scripts/with-services.py  --state DIR  SERVICE... up                # up and leave running
scripts/with-services.py  --state DIR down                          # stop what DIR records
scripts/with-services.py  --state DIR status                        # UP|DOWN <name> <ready> started|reused

SERVICE = --service NAME --cmd SHELL --ready URL|tcp:PORT
          [--cwd DIR] [--env K=V]... [--timeout SECONDS (default 120)]
          [--label K=V] [--fail-on REGEX] [--stop SHELL]
```

- `--ready`: a URL is ready on any HTTP status below 500 (certificates unchecked on `localhost` and `127.0.0.1`); `tcp:PORT` when a connect succeeds.
- `--stop`: for a one-shot command that starts its own processes and exits, such as `docker compose up -d`; stopping runs this, then kills the process group if it still runs.
- `--label`: stopping removes every container with this label. Without one, it removes the containers that appeared while the service started, which can catch a container another run started at the same moment.

It prints one line per event: `REUSED <name> <ready>`, `STARTED <name> <ready> <n>s`, `FAILED <name> <reason> (log <path>)`, `STOPPED <name>`, `WARN <text>`. A boot failure exits 1 without running the command; SIGHUP, SIGINT and SIGTERM exit 129, 130 and 143, after stopping. The state dir must be yours and writable only by you. The idea comes from the `with_server.py` helper in Anthropic's [webapp-testing skill](https://github.com/anthropics/skills/tree/main/skills/webapp-testing).
