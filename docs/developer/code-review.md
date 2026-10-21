# Code review roadmap

A route through the whole codebase for a full review, in an order where each step builds on the last. Each area lists where to look, what to check, and what's already known. Tick the boxes as you go.

```mermaid
flowchart LR
    O["1. Orientation"] --> E["2. Engine"] --> R["3. Request path"] --> M["4. Model calls"]
    M --> A["5. Accounts and security"] --> P["6. Privacy"] --> F["7. Frontend"] --> I["8. Infrastructure"] --> T["9. Tests"]
```

Earlier reviews, with their findings and what was fixed: [docs/reviews/](../reviews/). Finding ids (S, A, B, G) are cited in TECH_SPEC and commits.

## 1. Orientation (about an hour)

- [ ] [README](../../README.md), then TECH_SPEC §1–3 (the product, the core principle, the stages).
- [ ] [architecture.md](architecture.md): the layers and one request traced end to end.
- [ ] [data-model.md](data-model.md): the tables.
- [ ] Skim the decision log's titles (D1–D71). Most "why" questions are answered there.

## 2. The engine (`backend/app/engine`)

[engine.md](engine.md). The heart of the project and its portfolio claim: code decides what to teach.
- [ ] Pure: no I/O, no clock, no model. `grep -r "import" app/engine` should show only the standard library and itself.
- [ ] Deterministic: the same state always gives the same pick; ties broken by teaching order.
- [ ] Standings: every transition in the diagram has a test; nothing writes a standing outside `LearnerModel`.
- [ ] Policies behind Protocols, built in one place (`learning/policies.py`).
- **Known:** a learner who keeps failing one idea loops on it (D13, "stuck" detection deferred). Lesson mastery is a moving average, not BKT (§6 open question); reviews are FSRS (D73).

## 3. The request path (`app/api`, `app/learning`)

[architecture.md](architecture.md#one-request-end-to-end-answering-a-check-question).
- [ ] Every route has the right gate (`MemberDep`, `LearnerDep`, `AdminDep`, ...) and model-calling routes have `ModelCall`.
- [ ] Every lookup goes through the owner-scoped `Repository`; `ANY_OWNER` only in background jobs.
- [ ] No transaction stays open across a model call (`_end_read`), and conversation writes check `version` under `FOR UPDATE`.
- [ ] GETs don't write.
- [ ] Errors are `AppError` codes with wording; nothing internal reaches the browser.
- [ ] Use cases return views, never rows.
- **Look closely:** `learning/lessons.py` (530 lines) and `learning/path.py` hold most of the flow; `api/routes.py` is long.

## 4. Model calls (`app/tutor`, `app/llm`)

[model-calls.md](model-calls.md).
- [ ] Every prompt fences learner text (`_learner_input`) and anything shaped by it or the web (`_untrusted`).
- [ ] Every model output is validated before use: DAGs, score ranges, known keys.
- [ ] Every call is metered and audited (built only through `Tutors`).
- [ ] Citations: numbers point at real passages; nothing invented survives `citations.py`.
- [ ] Profiles: every `Task` in every table.
- **Known:** model output isn't moderated (D36, open). Evals (grader agreement, graph sanity, vocabulary, injection cases) are planned, not built (D9). `prompts.py` is long (670 lines).

## 5. Accounts and security (`app/accounts`, `app/api/deps.py`, `limits.py`)

[accounts-and-access.md](accounts-and-access.md).
- [ ] Token checks: issuer, audience or client, expiry, signature; unknown keys re-read at most every 5 minutes.
- [ ] Admin gate: Admin group, enrolment recorded, session signed in after it (D48).
- [ ] Invite only, admission and locking agree with each other (D61), and the sign-up check fails closed.
- [ ] Limits: spend caps before every call, the write limit, new anonymous learners, rejected tokens.
- [ ] Cookies (`__Host-`, HttpOnly, SameSite) and security headers on every response, errors included.
- [ ] `ENVIRONMENT=prod` refuses unsafe settings (`config.py`).
- **Known:** limits are per process (fine with one API, D41). No WAF yet. The pentest's findings: [2026-10-18-pentest.md](../reviews/2026-10-18-pentest.md).

## 6. Privacy and records

[privacy-and-data.md](privacy-and-data.md).
- [ ] The audit trail honors each learner's level, including in background jobs and 500s.
- [ ] Export: every table holding a learner's rows is in `accounts/export.py`.
- [ ] Removal: everything without a cascading foreign key is deleted by hand in `removal.py`.
- [ ] Scanners: bounded patterns only; the timing tests still pass.
- [ ] Retention purges cover every table that should expire.
- [ ] Legal texts match what's collected (`app/legal/texts/privacy.md`).
- **Known:** the legal texts are placeholders, not reviewed by a lawyer (D67). GDPR isn't met; the EU, EEA and UK are blocked instead (D69).

## 7. Frontend (`frontend/src`)

[frontend.md](frontend.md).
- [ ] All API traffic through `request()`. Each other `fetch` is deliberate (the health check, Cognito's own API in `lib/password.ts`).
- [ ] No curriculum decisions in the browser.
- [ ] No HTML from text; links checked.
- [ ] Hooks rules, effects that clean up, StrictMode's double effects handled.
- [ ] Accessibility: labels, roles, focus after replies, keyboard paths through dialogs.
- [ ] The phone layout (D64, D68).
- **Look closely:** `LessonChat.tsx` (400 lines) and `ConceptGraph.tsx` (350).

## 8. Infrastructure (`terraform/`, `deploy/`, `.github/`)

[cloud/infrastructure.md](../cloud/infrastructure.md).
- [ ] The deploy role's boundary, and each role trusting one workflow file on `main`.
- [ ] Only CloudFront reaches the server; only root reaches the metadata service; nothing runs as root.
- [ ] Secrets only in SSM and state; none in task definitions, logs or plans.
- [ ] CI's build jobs have no AWS access; actions pinned to commits.
- [ ] Alarms cover what matters.
- **Known:** backups stay in the same account (S27). One server, one zone. A deploy means a minute or two down (D66 layers 2 and 3 for later).

## 9. Tests

[testing.md](testing.md).
- [ ] The engine's tests read as a specification.
- [ ] `test_authorization.py` lists every route.
- [ ] Each e2e flow goes through the screens.
- [ ] Coverage gaps: `pytest --cov --cov-report=term-missing` in the backend container.

## Not built yet

So they aren't mistaken for gaps in what is built:
- "Refresh curriculum" (the settings button says "coming soon"): research before drawing a map, and reviewing a map against new sources (D15).
- Billing and plans beyond the free one (D8; `NoPayments`).
- Maintenance mode and zero-downtime deploys (D66 layers 2 and 3).
- An opt-out for promotional emails, needed before the first one is sent.
- A shared job queue (SQS) and shared limits (Redis), for more than one API process.
