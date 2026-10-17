# Architecture Style

How I (Drew) want software built. This file is project-agnostic and reused across projects; each project's CLAUDE.md adds its specifics (stack, which modules are "core", and so on).

**Who follows this:** every agent that writes or changes code, including subagents.

## Design

- **Design for alternatives.** When a behavior could reasonably be implemented more than one way (a scheduling rule, a branching strategy, an LLM provider, a layout), put it behind an interface (e.g. a Python `Protocol`) and select the implementation through a factory or config. That way alternatives can be tried later and eventually offered to users as options. Name the alternatives considered when recording the decision.
- **Keep core logic pure and deterministic.** Domain logic does no I/O and doesn't read the clock or other hidden state (callers pass `now`). Give it thorough unit tests.

## Environment

- **Everything runs in Docker.** Don't install packages, runtimes or tools on the host. Run, test, lint, migrate and add dependencies through `docker compose` (e.g. `docker compose run --rm backend pytest`). If a task seems to need a host install, stop and ask.
- Keep scripts and docs cross-platform where practical.
