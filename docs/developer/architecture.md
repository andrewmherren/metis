# Architecture

How the code is laid out and how a request flows through it. [TECH_SPEC.md](../../TECH_SPEC.md) records *why* each decision was made (cited below as D-numbers); this is the *how*. To run the app, see [setup.md](setup.md). Each area has a page of its own: [README.md](README.md).

## The one rule

**Code decides what to teach next; the model only teaches and grades.** The concept graph, the learner model and the picker are deterministic Python in `backend/app/engine` with no I/O. Prompts never decide what comes next.

## Layers

```mermaid
flowchart TD
    UI["frontend (React + TypeScript)<br/>pages, components, hooks"] -->|"HTTP /api (types generated from OpenAPI)"| API
    subgraph backend
        API["app/api<br/>routes, schemas, wording, deps, limits"] --> L["app/learning<br/>use cases, repository, jobs"]
        API --> ACC["app/accounts<br/>identity, learners, plans, usage"]
        L --> E["app/engine<br/>graph, learner model, picker, session rules, gauge<br/>(pure: no I/O)"]
        L --> T["app/tutor<br/>prompts, schemas, Tutor, citations"]
        T --> LLM["app/llm<br/>StructuredLLM, Researcher, profiles, pricing"]
        L --> DB[("Postgres<br/>app/models.py")]
        A["app/audit<br/>trail, review CLI"] -.records.- L
        A -.records.- LLM
    end
    LLM --> P["Claude / OpenAI / Ollama / fake"]
```

Dependencies point one way: `api → learning → engine / tutor → llm`. Nothing below `api` imports FastAPI; nothing in `engine` imports anything with I/O.

| Package | What lives there |
|---|---|
| `engine/` | Pure rules: `ConceptGraph`, `LearnerModel` (standings, mastery), `pick_next_concept`, `SessionPolicy`, `LoadGauge`, priorities. Callers pass `now`. |
| `learning/` | One class per use case (`Curricula`, `Path`, `Lessons`, `Assessments`, `Tangents`, `LearningGauge`, `Feedback`, the course `Advisor` (D59), `Sharing` (D60)) over an owner-scoped `Repository`. They return plain views (`views.py`), never ORM rows. Background work (`background.py`) runs through a `JobQueue` (`jobs.py`). |
| `tutor/` | Every model task (`Tutor`): writing maps, lessons and questions, grading, discussion, placement, research. Prompts, output schemas, citation numbering, and a fake model for tests and e2e. |
| `llm/` | Provider connectors behind `StructuredLLM` and `Researcher`; model profiles (which model per task, D32); prices. |
| `accounts/` | Sign-in (`IdentityProvider`), two-step sign-in (`TwoStep`, required for admins), the provider's accounts (`AccountDirectory`, for deleting one), learners and their settings, admins, proven emails, invites and admission (D51, D61), locking, user groups (D55), feature flags (D56), email sending (`email.py`) and what the emails say and look like (`emails.py`, `email_layout.html`, D74; Cognito's code emails too, through a Lambda that packages them, D89), plan limits, metering and spend caps, the security log, and a learner's own data: exporting it and deleting the account (`export.py`, `removal.py`, D52). |
| `privacy/` | Asking before personal information goes out (D62): `scanners.py` (layer 1, patterns; layer 2, Amazon Comprehend; redaction) and `guard.py` (`PersonalInfo.check`, called by every route that takes a learner's own words, and the security-log record of their answer). |
| `legal/` | The terms, privacy policy and the documents they include (`texts/`, Markdown with a version header), the registry of which need agreeing to (`documents.py`), and the agreements themselves (`agreements.py`, D67). |
| `audit/` | The audit trail (D20), its retention, and the review CLI. |
| `analytics/` | How the app is used, in aggregate (D70): `activity.py` records minutes of use per learner per day and each release's first start; `engagement.py` turns them into the dashboard's figures (pure); `report.py` reads the rows for it, without the admins. |
| `admin/` | The admin dashboard's use cases: runtime settings, usage, invites, users (D45), feedback review (D38), its Markdown export in a safe and a full level, and resolving many notes at once (D47, D49). |
| `runtime.py` | Settings an admin can change while the app runs, over `.env`, including model keys; what's built from them is rebuilt when they change. |
| `vault.py` | Encrypts the secrets entered in the dashboard, under `SECRETS_KEY` (D42). |
| `migrate.py` | Runs migrations under a Postgres advisory lock; the production image runs it on start (D41). |
| `api/` | Routes, request and response schemas, learner-facing wording for codes, dependency wiring, load limits. `internal.py` answers the app's own infrastructure (Cognito's sign-up check, D45). |

**Swappable by design** (each a Protocol with a factory, built from settings): LLM providers, the researcher, model profiles and their assignment, branch/verification/retrieval policies, session rules, a lesson's check policy (D65), the learning gauge, priority, sign-in provider, usage policy, payments, the job queue, the two personal-info scanners (D62).

## One request, end to end: answering a check question

`POST /api/lessons/{id}/reply` with `{"message": "...", "mode": "answer"}`:

```mermaid
sequenceDiagram
    participant B as Browser
    participant MW as Middleware
    participant D as deps.py
    participant UC as Lessons (use case)
    participant R as Repository
    participant E as engine
    participant T as Tutor
    participant M as Model
    B->>MW: POST /lessons/{id}/reply
    MW->>MW: bind AuditContext, size and write-rate checks
    MW->>D: route dependencies
    D->>D: Principal (token or cookie) → audit level, one model call in flight
    D->>UC: Lessons(session, tutor for this learner's profile + budget, ...)
    UC->>R: lesson + its map, scoped to the owner
    UC->>UC: end the read transaction (no DB transaction during a model call)
    UC->>T: continue_check(transcript)
    T->>M: Metered → Audited → provider (structured output)
    M-->>T: CheckTurn (score, reply, misconceptions)
    UC->>E: SessionPolicy.grade_round on a copy, then asks_again?
    opt still learning
        UC->>T: write_check_question (the next round)
    end
    UC->>R: SELECT ... FOR UPDATE, check version, save learner + messages, commit
    UC-->>D: ReplyResult (plain view, reassess? if a lesson was just learned)
    D->>D: submit Job(REASSESS) to the JobQueue
    D-->>B: ReplyOut (codes phrased by wording.py)
```

Things worth knowing from that trace:

- **Transactions:** a use case reads, calls `_end_read()`, calls the model (10–60 s), then writes in a short transaction. Nothing holds a connection or row lock while the model thinks.
- **No lost replies:** the write locks the lesson and checks its `version`. A racing reply gets 409.
- **Ownership:** the `Repository` is built for one owner; lookups of maps, lessons and assessments are scoped in the query. Background jobs use `ANY_OWNER` explicitly.
- **Cost:** each learner's `Tutor` wraps the model in `MeteredLLM` (daily caps, the app's budget) and `AuditedLLM` (the trail).
- **Errors** are `AppError(code, params)`; `wording.py` turns codes into sentences. Internal detail goes to logs and the audit trail, never the browser.

## Checklists

**Add a model task**
1. Output schema in `tutor/schemas.py` (no validation constraints; check ranges in `Tutor`).
2. Prompt in `tutor/prompts.py`. Learner text through `_learner_input`, anything else they or the web shaped through `_untrusted`.
3. A `Task` in `llm/profiles.py` and a tier and effort in **every** profile table.
4. A `Tutor` method using `self._generate(Task.X, ...)`; validate the output before returning.
5. A canned answer in `tutor/fake_llm.py`, and tests in `tests/tutor/`.

**Add a swappable policy**
1. A `Protocol` and a default implementation next to its peers (`engine/policies.py` for path rules).
2. A factory reading settings; wire it in `learning/policies.py` (`LearningPolicies`) or `api/deps.py`.
3. A setting in `config.py` and a commented line in `env.example`.

**Add an endpoint**
1. A use-case method returning a view from `learning/views.py`. Use cases built with `_use_case` already require a learner who may use the app (invite only, D38). Look things up through `self._repo` / `self._map(...)`, which are owner-scoped.
2. Request and response models in `api/schemas.py` (cap every free-text field). A request carrying the learner's own words, bound for the model or the team, subclasses `Checked`, and the route calls `personal_info.check(...)` before using them (D62).
3. The route in `api/routes.py`. GETs only read. Add `dependencies=[ModelCall]` if it may call the model.
4. Raise `AppError` subclasses with an `ErrorCode`, and add the wording.
5. `npm run gen:api`, then the frontend call in `src/api.ts`.
6. Add the route to `tests/api/test_authorization.py`.

**Add an engagement figure** (D70)
1. Compute it in `analytics/engagement.py` from the data already passed in; it stays pure. A test in `tests/analytics/` with a small calendar and known answers.
2. If it needs other rows, read them in `analytics/report.py`, leaving the admins out.
3. Add it to `EngagementOut` in `api/admin.py`, `npm run gen:api`, and draw it in `components/admin/EngagementPanel.tsx` with a line on how to read it.
4. New kinds of data about learners need the privacy policy updated first (a new version and `agree_from`, D67).

**Add a migration**
1. Change `models.py`.
2. `docker compose exec backend alembic revision --autogenerate -m "what changed"`, review the file, then `alembic upgrade head` (the dev server also runs it on start).

## Deployment

`terraform/bootstrap` holds Terraform's state bucket and the role GitHub deploys with; `terraform/app` is everything else (CloudFront, S3, the ECS server, Cognito, SES, SSM). `deploy/deploy.sh` builds the production images (`backend/Dockerfile.prod`, `deploy/proxy`), applies Terraform and uploads the web app; the manual **Plan** and **Deploy** workflows run it, each with its own AWS role (D43, D44). How it fits together and how to run it: [cloud/](../cloud/README.md) (D41).

## Glossary

| Term | Meaning |
|---|---|
| **Map / curriculum** | A topic's concept graph: concepts with prerequisites, areas (branches), importance and goal relevance. |
| **Standing** | Where the learner is with a concept: new, learning, passed, skipped (placed past it), keep practicing. |
| **Focus** | A concept the learner chose to learn; the picker works toward it. |
| **Probe** | A quick question on a prerequisite before teaching a chosen concept (D19). |
| **Verify** | A quick check on a skipped concept, every few lessons (D17). |
| **Review** | A question on a learned concept when FSRS says it's due, spread through the day by the course's settings; an early review ("retrieval") comes every few lessons when none is due (D73). |
| **Quick check** | Any one-round session (probe, verify, review, early review): a question, no lesson. |
| **Round** | One check question and the conversation about it, ending in a grade. |
| **Gauge zone** | The learning gauge's reading: green, yellow, red (D26). |
| **Parked question** | A question about a later concept, saved for that lesson. |
| **Placement** | Skipping concepts the learner already knows: the brief assessment, and after each lesson (D22, D24). |
| **Profile** | Which model and effort each task uses (D32). |
| **Principal** | Who's asking: an account, an anonymous learner, or a visitor. |
