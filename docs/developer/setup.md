# Setup and Maintenance

How to run the app locally and keep it healthy. Everything runs in Docker; nothing is installed on the host except Docker and git. Running it on AWS: [cloud/](../cloud/README.md).

## First-time setup

1. Copy `env.example` to `.env` and fill in:
   - `APP_NAME`: the display name (shown in the app and on the sign-in pages).
   - `ANTHROPIC_API_KEY`: your Claude API key (or add it later in the admin dashboard, under Model keys).
   - The rest have working defaults; each is explained in `env.example`.
2. Start everything: `docker compose up -d --build`
3. Open http://localhost:5173.

| Service | URL | Notes |
|---|---|---|
| Frontend | http://localhost:5173 | Vite dev server, reloads on save |
| Backend | http://localhost:8000 (API docs at `/docs`) | FastAPI, reloads on save; runs migrations on start |
| Keycloak | http://localhost:8080 | Local sign-in provider |
| Postgres 18 | localhost:5432 | Data in the `pgdata18` volume |

## Admin, invites and email

- **The first admin:** set `ADMIN_EMAIL` in `.env` to your email. Sign in with it and confirm the email (account menu > Send me a link; the email arrives in Mailpit). You're then an admin, and **Admin dashboard** appears in the account menu. Messages that tell someone to get in touch (a locked account) show `SUPPORT_EMAIL`, else `ADMIN_EMAIL`.
- **Mailpit** (http://localhost:8025) catches every email the app sends locally: invites and verification links. Nothing leaves your machine. In production, set the `SMTP_*` settings to Amazon SES (see `env.example`).
- **The dashboard** (`/admin`):
  - Feedback review, invites, usage and dev options.
  - **Users:** search, make admins, delete learners. Locally, deleting leaves the Keycloak account in place; on AWS it removes the Cognito account too.
  - **Settings:** changes most limits and teaching knobs live, including the model provider and models. A setting changed there overrides `.env` until you reset it.
  - **Model keys:** an API key saved here replaces the one in `.env`. It's stored encrypted under `SECRETS_KEY` and never shown again; locally a fixed development key is used, so nothing needs setting.
- **Personal information (D62):** before a topic, answer, question or note goes out, it's checked for emails, phone and card numbers and the like, and the learner is asked: cancel, send without it, or send anyway. Their answer (the kinds found, never the text) goes in their security log. The deeper check by Amazon Comprehend (names, addresses) only works on AWS, and only for those with the **Deep personal-info check** feature flag, which starts off; turn it on for a group under Features.
- **Invite only:** turn it on in the dashboard's Settings. Then invite people under Invites. They sign up with the invited email and confirm it.

## Accounts and Keycloak

- Learners can use the app without an account (a browser cookie; 2 maps). **Create account** (top right) signs up through the local Keycloak, which raises the limit and keeps maps across devices.
- The realm (`keycloak/realm-teacher.json`) is imported on Keycloak's first start. No accounts are seeded; create your own from the app.
- Settings (top right, signed in only) include the **Activity log** level. It's off by default; set it to **Full** on your own account when debugging, since the audit trail only records what each learner allows.
- **Admin console (optional):** set `KEYCLOAK_ADMIN_PASSWORD` in `.env`, then `docker compose up -d keycloak`. The admin user is only created on a fresh Keycloak volume. If it was already initialized:
  ```bash
  docker compose rm -sf keycloak
  docker volume rm teacher_keycloak   # also deletes the accounts created in Keycloak
  docker compose up -d keycloak
  ```
- **"Already authenticated as a different user":** a leftover Keycloak session. Clear cookies for `localhost:8080` or use a fresh browser window.
- Leave `KEYCLOAK_ADMIN_PASSWORD` empty when you don't need the console; no admin user is created then.

## Models and cost

- `LLM_PROVIDER`: `anthropic` (default), `openai`, `ollama` (on the host) or `fake` (canned responses, free; for UI work and tests).
- **Which model does which task:** the tables in `backend/app/llm/profiles.py`. Each task uses the smart or the fast model (`SMART_MODEL`, `FAST_MODEL`; Anthropic defaults are Opus 5.5 and Haiku 5.5).
  - `MODEL_PROFILE`: `mixed` (default), `smart` or `fast`.
  - Someone's own profile wins over it (TECH_SPEC D57): they choose it in Dev settings (a feature flag), an admin sets it in Users, or from the command line:
    ```bash
    docker compose exec backend python -m app.llm.assign list
    docker compose exec backend python -m app.accounts.admin find you@example.com   # your learner id
    docker compose exec backend python -m app.llm.assign set <learner id> fast      # or: default
    ```
- **Citations** (`CITATIONS=true` by default): lessons are written from a web search and cite what they used. Each search costs about 1 cent plus the pages read, and adds roughly 20-40 seconds to preparing a lesson. Set `CITATIONS=false` to turn it off.
- **Continuous placement** (`CONTINUOUS_PLACEMENT=true` by default): one extra model call, in the background, each time a lesson is learned.
- After changing `.env`: `docker compose up -d --force-recreate backend`. A container only reads `.env` when it's created; `docker compose restart` keeps the old values. Settings changed in the admin dashboard take effect within seconds and win over `.env` until reset there.

## Day to day

- **Logs:** `docker compose logs -f backend` (or `frontend`, `keycloak`).
- **Feedback and the audit trail** (the Feedback button and what the app recorded):
  ```bash
  docker compose exec backend python -m app.audit.review notes          # open feedback
  docker compose exec backend python -m app.audit.review note 42        # a note with its timeline
  docker compose exec backend python -m app.audit.review recent --minutes 30
  docker compose exec backend python -m app.audit.review resolve 42
  ```
- **Accounts:** `docker compose exec backend python -m app.accounts.admin find <email>` (learner ids), `... security --days 7` (the security log), `... claim-orphans <learner id>` (maps from before accounts had owners).
- **Cost:** `docker compose exec backend python -m app.accounts.usage_report --days 7`.
- **Learning gauge report:** `docker compose exec backend python -m app.learning.load_report`.
- Audit events are deleted after `AUDIT_RETENTION_DAYS` (default 14).
- **Engagement** (Admin > Engagement, D70): minutes of use are counted while the app is open and in use, by days in `ANALYTICS_TIME_ZONE` (default America/Chicago), and kept for `ACTIVITY_RETENTION_DAYS` (default 760). In development there are no release markers: `APP_VERSION` is only set in production.

## Checks and tests

CI (`.github/workflows/ci.yml`) runs all of these on every pull request, plus dependency audits (D91: not again after the merge, so merge only once its checks pass, with the branch up to date with `main`). Run them before committing (all in Docker); `git config core.hooksPath .githooks` adds a pre-commit hook for the fast ones (lint and types). Backend coverage must stay at 85% or more (`pytest --cov`).

```bash
docker compose exec backend sh -c "ruff check . && pyright && pytest -q"
docker compose exec frontend sh -c "npx tsc --noEmit -p . && npx eslint . && npx vitest run"
docker compose exec frontend npm run gen:api   # after changing API schemas
```

End-to-end tests run on their own stack (fake model, own database), started by the run:

```bash
docker compose --profile e2e run --rm e2e
docker compose --profile e2e stop              # optional, afterwards
```

**The grading eval** (D90) asks the real grader about 80 answers with known verdicts. It costs real money (well under $1 a run with Claude), so it's run by hand, not in CI. It uses the provider in `.env`; for production's, Claude:

```bash
docker compose exec -e LLM_PROVIDER=anthropic backend python -m evals.grading.run
docker compose exec -e LLM_PROVIDER=anthropic backend python -m evals.grading.run --limit 5   # a quick try
```

It prints each disagreement side by side, then one summary line: agreement on the clear cases, false passes, partly right answers on their own, the cost, and whether it meets the bar (90% agreement, at most 5% of wrong answers passed). It exits non-zero below the bar. The cases and their labels are `backend/evals/grading/cases.toml`; a `--profile` other than `MODEL_PROFILE` compares profiles.

## Database

- Migrations run automatically when the backend starts.
- After changing `backend/app/models.py`, create one: `docker compose exec backend alembic revision --autogenerate -m "what changed"`. Review the generated file; it's formatted automatically.
- Reset everything (deletes all maps and progress): `docker compose down -v`, then `docker compose up -d`.

## Updating dependencies

- Backend: edit `backend/pyproject.toml`, run `docker compose exec backend uv lock`, then `docker compose build backend && docker compose up -d backend`.
- Frontend: `docker compose exec frontend npm install <package>@<version>`, then `docker compose build frontend && docker compose up -d -V frontend` (`-V` refreshes the `node_modules` volume). The e2e stack has its own: `docker compose --profile e2e up -d --build -V frontend-e2e`.
- Dependabot opens monthly pull requests for patch and minor updates; merge them once CI passes. It never proposes major versions or a new Python for the images (TECH_SPEC D71): do those by hand, one branch each, after reading the changelog.
