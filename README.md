# Metis

An AI tutor that teaches any topic in prerequisite order. It maps the subject, places you on the map, teaches one idea at a time, checks that you understood, brings ideas back for review, and cites the sources its lessons were written from.

**The core idea:** code decides _what_ to teach next (a concept graph, a learner model and a picker); the model only _teaches_ and _grades_.

![home page](`docs/images/home.png`)

![a course's map](`docs/images/map.png`)

![a lesson and its check](`docs/images/lesson.png`)

## Status

A working alpha, live on AWS and invite only. One developer, started in October 2026.

## How it works

- **The engine** (`backend/app/engine`): pure, deterministic Python, with no I/O and no clock reads. It holds the concept graph, the learner model, the picker and the review schedule (FSRS). Every rule that could reasonably be done another way sits behind a `Protocol` and a factory, so alternatives can be tried side by side.
- **The model** writes the map, the lessons and the questions, and grades answers, through one provider interface: Claude by default, with OpenAI and Ollama alternatives. Learner text and web passages are fenced as untrusted in every prompt.
- **The app:** FastAPI, SQLAlchemy and Postgres; React and TypeScript with Vite; sign-in through OpenID Connect (Keycloak locally, Cognito on AWS).
- **On AWS:** ECS on one arm64 server behind CloudFront, built with Terraform and deployed by manual GitHub Actions workflows that sign in to AWS with OIDC, not stored keys. About $24 a month.

More: [architecture](docs/developer/architecture.md) and [the engine](docs/developer/engine.md).

## Built with an AI agent

Most of the code, tests and documentation were written by Claude (Claude Code), working in an isolated VM. I set the direction, make the product and design calls, review every change and merge it. Showing that way of working is part of the point of this repository:

- [`CLAUDE.md`](CLAUDE.md) and [`.claude/rules/`](.claude/rules/) are the agent's standing instructions: how to design, test, document and use git.
- [`.claude/hooks/`](.claude/hooks/) enforce the hard rules: the agent can't read secret files, push to `main` or change remotes.
- [`TECH_SPEC.md`](TECH_SPEC.md) records 96 decisions, each with what was considered and why.
- [`docs/reviews/`](docs/reviews/) holds the security, pentest and GDPR reviews the agent ran on its own work, each marked as such, with what was fixed.
- [`history/`](history/) tells how the project got here, starting from the conversation that began it.

## Evidence it works

- About 600 backend tests, with an 85% coverage floor in CI; unit tests on the frontend; 22 end-to-end tests in a real browser against a fake model.
- Lint, types (pyright, `tsc`), dependency audits and Terraform validation on every pull request.
- A grading eval: 95 labeled answers across five topics, run against the real grader ([D90](TECH_SPEC.md)).

## Run it locally

Needs Docker and git.

```bash
cp env.example .env          # set ANTHROPIC_API_KEY, or LLM_PROVIDER=fake for no model at all
docker compose up -d --build
```

Then open http://localhost:5173. More in [setup](docs/developer/setup.md); running it on AWS: [docs/cloud/](docs/cloud/README.md).

## Documentation

| For                 | Go to                                                                            |
| ------------------- | -------------------------------------------------------------------------------- |
| Developers          | [docs/developer/](docs/developer/README.md)                                      |
| Product and support | [docs/product/](docs/product/README.md), [docs/support/](docs/support/README.md) |
| Learners            | [docs/customer/](docs/customer/README.md)                                        |
| AWS and operations  | [docs/cloud/](docs/cloud/README.md)                                              |

## License

Copyright © 2026 Liminal Spark LLC. All rights reserved. The code is public for reading and evaluation only; see [LICENSE](LICENSE).
