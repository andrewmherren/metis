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

## Development rules

- **Everything runs in Docker.** Don't install packages, runtimes or tools on the host. Run, test, lint, migrate and add dependencies through `docker compose` (e.g. `docker compose run --rm backend pytest`). If a task seems to need a host install, stop and ask.
- Secrets (API keys) live in `.env`, which is git-ignored. Provide `.env.example` instead.
- The engine (graph, learner model, picker) is deterministic: give it thorough unit tests.
- Host shell is Windows (PowerShell / Git Bash). Keep scripts and docs cross-platform where practical.

## Documentation upkeep (required)

1. **[TECH_SPEC.md](TECH_SPEC.md):** when a technical decision is made, changed or reversed, record it in the decision log with status and date. Mark replaced decisions *Superseded* rather than deleting them.
2. **[History/Timeline.md](History/Timeline.md):** keep this up to date as a **documentary-style account** of how the project evolves. Add an entry at meaningful milestones: a stage completed, a pivot, a key decision and why, a surprising finding, a dead end abandoned. Write narrative prose: what happened, why, what changed. It is **not** a changelog or a word-for-word log. Skip routine work, and keep each entry to a few short paragraphs.
3. **[History/Inception.md](History/Inception.md)** is a fixed record of the founding conversation. Don't edit it.
