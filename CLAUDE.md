# CLAUDE.md

## Project

An AI tutor web app that teaches any topic in prerequisite order: map the territory, place the learner, teach one concept at a time, check understanding, review, park tangents. See [TECH_SPEC.md](TECH_SPEC.md) for the full spec, staged plan and decision log.

**Core principle:** code decides *what* to teach next (concept graph + learner model + picker); the LLM only *teaches* and *grades*. Don't move curriculum decisions into prompts.

## Context on the owner

Drew is a software engineer with ten years as a tech lead, building this both as a useful learning tool and as a **portfolio project**. That means:
- Code quality, architecture, tests and clear commit history matter, not just working features.
- Explain non-obvious design decisions; Drew should be able to defend every one.
- Move fast, but build real thin slices of the final product rather than throwaway prototypes.

Eventual users are mostly non-AI people: zero setup, plain-language UI.

## Stack

- **Backend:** Python, FastAPI (proposed: SQLAlchemy 2.x, Alembic, uv, pytest, ruff)
- **Frontend:** React (proposed: TypeScript + Vite)
- **DB:** Postgres (proposed, from Stage 1)
- **LLM:** all model calls go through the internal provider interface; Claude is the default. Never call an SDK directly from feature code.
- **Hosting:** AWS via Terraform in `terraform/`. **Don't create this until Stage 2 (deployment).**

## Working style (required for any agent that talks with Drew)

Follow [WORKING_STYLE.md](WORKING_STYLE.md): short Done/Next replies in bullets, the `NextSteps/` task files, and `NextSteps/project_view.md`. Subagents that never talk with Drew can skip it.

## Development rules

- **Everything runs in Docker.** Don't install packages, runtimes or tools on the host. Run, test, lint, migrate and add dependencies through `docker compose` (e.g. `docker compose run --rm backend pytest`). If a task seems to need a host install, stop and ask.
- The engine (graph, learner model, picker) is deterministic: give it thorough unit tests.
- **Design for alternatives.** When a behavior could reasonably be implemented more than one way (a scheduling rule, a branching strategy, an LLM provider, a layout), put it behind an interface (Protocol) and select the implementation through a factory or config. That way alternatives can be tried later and eventually offered to users as options. Name the alternatives considered in the TECH_SPEC decision.
- Host shell is Windows (PowerShell / Git Bash). Keep scripts and docs cross-platform where practical.

## Git: local only

- Local git work only: status, diff, add, commit, branch.
- **Never** push, pull, fetch, add or change remotes, or use `gh`. Drew manages GitHub manually. These commands are also denied in `.claude/settings.json`.

## Secrets (hard rule)

- **Never read, print, grep or cat secret files or secret values**, by any tool or command. This covers:
  - `.env` and `.env.*`
  - private keys and certs (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `~/.ssh/`)
  - Terraform `*.tfvars` and `*.tfstate`
  - cloud and Git credential stores (`~/.aws/credentials`, GitHub CLI `hosts.yml`, `~/.git-credentials`, `~/.npmrc`, `~/.docker/config.json`)
- Never dump environment variables (host or container), never run `docker inspect`, and never run `docker compose config` without `--no-interpolate`.
- The template for `.env` is `env.example` (no leading dot, placeholders only). To add a new secret, add a placeholder to `env.example` and tell Drew to set the real value in `.env`.
- Enforcement: `permissions.deny` and the hook in `.claude/settings.json`, plus Drew's user-level secrets hook. If a command gets blocked, don't work around it; ask.

## Documentation upkeep (required)

1. **[TECH_SPEC.md](TECH_SPEC.md):** when a technical decision is made, changed or reversed, record it in the decision log with status and date. Mark replaced decisions *Superseded* rather than deleting them.
2. **[History/Timeline.md](History/Timeline.md):** keep this up to date as a **documentary-style account** of how the project evolves. Add an entry at meaningful milestones: a stage completed, a pivot, a key decision and why, a surprising finding, a dead end abandoned. Write narrative prose: what happened, why, what changed. It is **not** a changelog or a word-for-word log. Skip routine work, and keep each entry to a few short paragraphs.
3. **[History/Inception.md](History/Inception.md)** is a fixed record of the founding conversation. Don't edit it.
