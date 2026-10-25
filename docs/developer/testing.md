# Tests and checks

Everything runs in Docker, the same way in CI (`.github/workflows/ci.yml`) and on a laptop. Commands: [setup.md](setup.md#checks-and-tests).

## What runs where

| Suite | Where | What it covers |
|---|---|---|
| Backend unit and API tests | `backend/tests/` (pytest, against a real Postgres) | Everything in `app/`. Coverage must stay at 85% or more |
| Frontend unit tests | `frontend/src/**/*.test.ts` (Vitest) | The pure helpers in `lib/` and a few components' logic |
| End-to-end | `e2e/tests/*.spec.ts` (Playwright, Chromium) | Real screens against their own stack on the fake model ([e2e/README.md](../../e2e/README.md)) |
| Static checks | ruff, pyright, tsc, ESLint, `check:api`, `terraform fmt` and `validate` | Style, types, the API contract, Terraform |
| Dependency audits | pip-audit `--strict`, npm audit | Known vulnerabilities. A new advisory fails every branch until it's fixed on `main` |
| Production images | CI's `production-images` job: when a change touches the images' inputs (Dockerfiles, `pyproject.toml`, `uv.lock`), or always while the repository variable `PRODUCTION_IMAGES_CHECK` is `true` (D71) | The API image imports the app; Caddy has its Route 53 module (D71) |
| Production images | CI's `production-images` job | The API image imports the app; Caddy has its Route 53 module (D71) |
| Grading eval | `backend/evals/grading/` (by hand, a real provider; [setup.md](setup.md#checks-and-tests)) | Whether the grader agrees with labeled answers: agreement, false passes (D90). `tests/evals/` tests its harness without a model |

## Backend tests, by folder

| Folder | Tests |
|---|---|
| `engine/` | The pure core: graph validation, standings, the picker's order, probes, placement, priority, session rules, check policies, the gauge. Small hand-made graphs with known answers |
| `learning/` | Use cases over a real database |
| `tutor/` | Prompt fencing, citations, profiles, the providers' clients (with fake transports), resources |
| `api/` | Routes end to end on the fake model: the learning flow, accounts, admin, limits, sharing, the advisor, personal info, legal, activity, hardening (headers, sizes), and `test_authorization.py`, which tries every route as the wrong learner |
| `privacy/` | The scanners, including timing hostile inputs |
| `audit/`, `admin/`, `analytics/` | The trail and its retention, feedback exports, engagement figures |

`conftest.py` builds the schema once per run and gives each test a session inside a transaction that's rolled back, a clock the test moves by hand, and the fake model. Before the app is imported, it sets `LLM_PROVIDER=fake` and clears the other model settings, so the model named in your `.env` never changes the results. Sign-in and the rate limit are off unless a test turns them on. Tests run with the audit recorder's default off, as in production.

## End-to-end tests

- Each test makes its own map (topics start with `e2e:`) and deletes it.
- They go through the screens. `helpers.startMap` ticks the home page's agreement box, since a test that skips a screen through the API hides a missing screen (D67's amendment). An API shortcut is fine only when another test covers that step through the UI.
- They refuse to run unless the backend reports the fake model, so they never spend money.
- Files: `learning`, `accounts`, `legal`, `personal-info`, `feedback`, `settings`, `phone` (the small-screen layout), `updating` (the deploy banner).

## Rules

- A test that fails because a feature is incomplete stays failing, or is skipped with a reason naming what's missing. Never work around it (ENGINEERING_STYLE).
- New endpoint: add it to `test_authorization.py`.
- New model task: a canned answer in `tutor/fake_llm.py`, or the API and e2e tests can't reach it.
- New screen or flow: an e2e test through it.
- `main` stays deployable after every commit: a server-side gate doesn't land before its screens.
