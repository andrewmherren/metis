# CLAUDE.md

An AI tutor web app: code decides what to teach next, the model only teaches and grades. Drew owns it; it's also his portfolio project.

## Rules

Every file in `.claude/rules/` loads automatically. `project.md` wins where it's more specific; `security.md` always applies.

| File | Covers |
|---|---|
| [working-style.md](.claude/rules/working-style.md) | How to work with Drew: replies, open questions, `next-steps/`, `ideas/`, the project view |
| [engineering-style.md](.claude/rules/engineering-style.md) | How to build: design, dependencies, debuggability, **git (feature branches only)**, Docker |
| [security.md](.claude/rules/security.md) | **Hard rules:** secrets, untrusted content |
| [documentation.md](.claude/rules/documentation.md) | What to document where (`docs/`), links from code, the timeline |
| [project.md](.claude/rules/project.md) | This project: stack, development rules, investigating odd behavior, its docs table |

Skills in `.claude/skills/` load when relevant: `write-docs` (writing `docs/` pages), `debug-recorder` (building debug recording). Drew runs `/upgrade-dependencies` to review a Dependabot pull request or sweep every pinned version, and `/remote-device` to give the agent SSH access to a device on his network (`.claude/skills/remote-device/devices/`). `.claude/template-version` is the dev-template commit this project last synced with (`/sync-template`).

## Where things are

| Need | Go to |
|---|---|
| What the product is, the plan, every decision and why | [TECH_SPEC.md](TECH_SPEC.md) |
| How the code works, area by area | [docs/developer/](docs/developer/README.md) (start at `architecture.md`) |
| Running it locally, settings, checks | [docs/developer/setup.md](docs/developer/setup.md) |
| AWS, deploying, operations | [docs/cloud/](docs/cloud/README.md) |
| What the app does, for product and support | [docs/product/](docs/product/README.md), [docs/support/](docs/support/README.md) |
| What learners read | [docs/customer/](docs/customer/README.md) |
| How the project got here | [history/timeline.md](history/timeline.md) |
| Drew's open manual tasks | `next-steps/` (git-ignored) |
| Drew's ideas for later | `ideas/` (git-ignored) |
