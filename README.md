# AI Tutor (working name; the display name comes from `APP_NAME`)

An AI tutor that teaches any topic in prerequisite order. It maps the subject, places you on the map, teaches one idea at a time, checks understanding, brings ideas back for review, and cites the sources its lessons were written from.

**Core idea:** code decides *what* to teach next (concept graph, learner model, picker); the LLM only *teaches* and *grades*.

- **Stack:** FastAPI + SQLAlchemy + Postgres, React + TypeScript + Vite, Claude (behind a provider interface), Keycloak for sign-in locally. Everything runs in Docker.
- **Run it:** see [docs/developer/setup.md](docs/developer/setup.md).
- **How the code fits together:** [docs/developer/architecture.md](docs/developer/architecture.md).
- **Run it on AWS:** [docs/cloud/](docs/cloud/README.md) (ECS on one server behind CloudFront, about $24/month).
- **Design and decisions:** [TECH_SPEC.md](TECH_SPEC.md). **How it evolved:** [History/Timeline.md](History/Timeline.md).
