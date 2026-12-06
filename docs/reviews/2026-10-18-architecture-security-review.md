# Architecture & Security Review (2026-10-18)

> **Who ran it:** Claude (Claude Code, the agent that builds this app), at Drew's request, on code it had largely written itself. By reading the code, with probes against the local stack and its database. Not an independent assessment.

Scope: the whole repo as of 2026-10-18, before the fixes below (backend, frontend, compose, Keycloak realm, tests, docs). Lenses: maintainability, flexibility, expandability, onboarding; OWASP Top 10 (2021) plus OWASP LLM Top 10; general bugs.

Findings are numbered (**B** bugs, **S** security, **A** architecture) so commits and TECH_SPEC entries can cite them, e.g. "review S1".

---

## Summary

- **Overall:** strong for its stage. The engine is pure (no I/O imports, verified), the swappable rules sit behind Protocols and factories, every map lookup is scoped to its owner, JWT verification is correct, no SQL is built from strings, React renders model text as plain text, and LLM output is checked against the graph and clamped.
- **Biggest risks before the Stage 2 beta:**
  1. **Unlimited LLM spend** (S1) and **threadpool exhaustion** (S2): one anonymous browser can run up an unlimited Opus and web-search bill, or stall the server.
  2. **The audit trail silently drops two event types** (B1, B2): every REQUEST event and every unexpected 500. Confirmed with a probe and in the live DB.
  3. **Error text and learner text leak where they shouldn't** (S6, S7).
- **Biggest onboarding gap:** no CI, and no architecture walkthrough (A1, A8).

---

## Bugs

### B1. REQUEST audit events are never recorded (Medium, confirmed)

- `main.py:68` records REQUEST events in an `@app.middleware("http")` (Starlette `BaseHTTPMiddleware`). That middleware runs the endpoint in a **child task**, so the learner's level set by `get_principal` (`deps.py:91`, `set_ids(level=...)`) never comes back to it. The middleware sees `level=None`, which falls back to the default OFF (`main.py:55`).
- Evidence:
  - Probe in the backend container: endpoint sees `full`, middleware afterwards sees `None`.
  - Live DB: the newest `request` event is 02:18 UTC, before the D27 commit (02:27 UTC). Drew's FULL account has `decision` and `llm_call` events after that, but no `request` events.
- Why the tests miss it: the `audit_events` fixture sets the recorder default to FULL (`tests/conftest.py:73`), so the fallback hides the missing level.

### B2. Unexpected 500s are never audited (Medium, confirmed)

- Same cause. `_unexpected` (`main.py:137`) runs in `ServerErrorMiddleware`, outside the middleware's child task, so its `_audit_error` call sees level OFF. A probe confirmed it: handled errors (`LLMError` → 502) are recorded; a `RuntimeError` → 500 is not.
- These are the errors the audit trail (D20) most needs to catch.
- **Fix for B1 and B2:** have the middleware create a mutable per-request holder (e.g. `request.state.audit_level`, or a small mutable object bound in the contextvar) and have `get_principal` fill it in. Add a test with the recorder default **OFF** and a FULL learner, covering a REQUEST event and an unexpected 500.

### B3. Every poll of a generating map runs a global write (Low)

- `Curricula.get` (`learning/curricula.py:53`) calls `fail_stale_generation`, an `UPDATE` across **all** learners' maps, on every `GET /curricula/{id}` while a map is generating. The UI polls every 800 ms (`CurriculumPage.tsx:9`).
- Fix: scope it to this curriculum id. Keep the global sweep at startup and, later, in the job runner.

### B4. GET endpoints with side effects (Low)

- `GET /curricula/{id}` can schedule LLM scoring (`routes.py:72`) and write to the database (B3). Cross-site top-level GETs carry `SameSite=Lax` cookies, so another site can trigger them. The scoring claim prevents duplicates, so today the cost is small.
- Rule to keep: GETs don't spend money or write. Move scoring to approval or to the job queue (A4).

### B5. Racing `/next` calls each pay for a whole lesson (Low)

- `Path._open` handles the race correctly (the unique index plus an `IntegrityError` fallback), but both requests have already paid for research and lesson writing, and one result is thrown away. A double-click on "Next" means double the cost.
- Fix: claim the slot before the model call (an advisory lock or a "preparing" row), or debounce in the UI.

### B6. Anonymous learners and e2e data pile up (Low)

- The dev DB has 33 anonymous learners. The e2e suite runs against the dev database, and every run creates and deletes maps (visible as bursts of `map_deleted` and `limit_reached` in `security_events`).
- Fix: give e2e its own database. Add retention for anonymous learners idle more than N days; prod needs this for privacy as well.

---

## Security

### S1. Unbounded LLM consumption (High before Stage 2)

OWASP A04 Insecure Design; API4:2023; LLM10 Unbounded Consumption.

- The only limit is maps per learner (`accounts/plans.py`). Within one map, these are unlimited: `/next`, `/reply` (ask mode: up to 3 web searches plus 2 model calls), `/questions`, `/more`, `/assessment`, `/resources`.
- Clearing the cookie gives a fresh anonymous learner (accepted in D27 for casual overuse). Every visitor `POST /curricula` creates a `learners` row.
- There's no rate limit anywhere and no cap on request body size.
- Fix (the seams already exist):
  - Add `may_call_model(kind, plan, usage)` to `UsagePolicy`.
  - Add a `MeteredLLM` decorator next to `AuditedLLM` that writes tokens and cost per learner to a usage table (also serves D32 profile trials).
  - Rate-limit per learner and per IP: slowapi (MIT) in-app, or the AWS edge (WAF / API Gateway).
  - Add a global daily budget with a kill switch and a billing alarm.

### S2. Threadpool exhaustion (Medium now, High when public)

- Endpoints are sync `def` and hold an AnyIO worker (40 by default) for the whole model call. No client sets a timeout: the Anthropic SDK default is 10 minutes with 2 retries (`llm/anthropic_client.py:17`, `anthropic_research.py:26`).
- About 40 concurrent slow requests stall every endpoint, including `/api/me` and health.
- Fix:
  - Set an explicit `timeout=` and `max_retries=` on every client.
  - Allow one or two in-flight model calls per learner.
  - Long work goes to the job queue (D18 / A4).
  - Optionally use the async SDK clients.

### S3. No HTTP hardening headers; API docs exposed (Medium for deploy)

OWASP A05.

- Missing: Content-Security-Policy, `X-Content-Type-Options`, `frame-ancestors` / `X-Frame-Options`, `Referrer-Policy`, HSTS. `/docs` and `/openapi.json` are public.
- Since tokens live in localStorage (S4), CSP is the main backstop against XSS.
- Fix: set headers at CloudFront or the ALB, or in a small middleware. Turn docs off outside dev (A6).

### S4. Access and refresh tokens in localStorage (Medium; accepted trade-off)

- Recorded in D27. Any XSS can read the tokens. Current mitigations: the 300 s access-token lifetime (good) and React's text rendering.
- To add:
  - CSP (S3).
  - Refresh-token rotation (`revokeRefreshToken: true` in the realm; Cognito has its own setting).
- The alternative: a backend-for-frontend, where the server holds the tokens and the browser gets an HttpOnly session cookie.

### S5. The prompt-injection boundary is easy to bypass (Medium)

LLM01 Prompt Injection.

- `_learner_input` (`tutor/prompts.py:84`) doesn't neutralize `</learner_input>` inside learner text, so one line of text escapes the tag.
- The topic goes into prompts **untagged** at `lesson_research_prompt` ("a course on {topic}") and `assessment_prompt` ("Subject: {topic}"). Concept titles and summaries are generated from the topic, which makes a second-order path.
- Web-search excerpts go in untagged (`prompts.py:155`), an indirect injection path.
- Model-written fields derived from learner text go back into later prompts **untagged**, so an injection can survive one model call and reach the next:
  - `search_query` (written from the learner's question) → `question_research_prompt` ("A starting search: {query}", `prompts.py:143`), which drives the web-search tool.
  - `misconceptions` (the grader's paraphrase of the learner's answers) → `reassessment_prompt` (`prompts.py:398`), which decides which concepts to skip.
- The grade is the model's call alone. The learner can argue the grader into a pass (`CheckTurn.score`) or the placement assessor into skipping concepts (`known_concept_ids`). Code range-checks the values, but no signal outside the model confirms them.
- Model output isn't moderated. Whatever an injection gets the model to say is shown under the product's name.
- Impact today stays within the learner's own data: they can inflate their own grades, steer the web-search tool, or get off-mission output under the product's name. It grows with certificates, shared maps or more tools.
- Fix:
  - Strip or escape the tag, or use a random delimiter per call.
  - Tag the topic everywhere.
  - Wrap sources in `<source>` tags with an "untrusted" instruction.
  - Tag model-written fields that came from learner text (`search_query`, `misconceptions`) as untrusted when they go into later prompts.
  - If grades ever count beyond the learner (certificates, shared progress), don't let one model call decide them. Add a second grader or a check with known answers.
  - Optionally add a moderation pass on output, e.g. a fast-model classifier or the provider's moderation.
  - Add injection cases to the eval set (D9).

### S6. Internal error text reaches the UI (Medium)

OWASP A05 / A09.

- `CurriculumGenerator.run` stores `str(exc)` in `curricula.error` (`learning/background.py:185`), and the UI shows it (`CurriculumPage.tsx:59`).
- `LLMError` wraps the provider's exception text (`Claude request failed: {exc}`, which includes status, request ids and the provider's error body). Any unexpected exception lands there too, e.g. SQLAlchemy errors with SQL and parameters.
- 503 `ConfigError` responses name settings to the client.
- Fix: store an error **code** plus a learner-facing message (like the existing `WhyCode` + `wording.py` pattern). Keep the detail in logs and the audit trail.

### S7. "Standard" audit level records what the learner typed (Medium, privacy)

- D27 promises "nothing you typed" at Standard, but some learner text goes in `data` (always kept) instead of `sensitive` (redacted):
  - `learning/background.py:214`: `data={"topic": topic}`
  - reassessment `note` and nudge `reason` (`background.py:375-381`): the model's paraphrase of the learner's answers
  - `error` strings, which can echo input
- Fix: move these to `sensitive`. Add a test that runs a flow at STANDARD and asserts the topic string appears in no event's `data`.

### S8. Unauthenticated write amplification (Low-Medium)

- Every bad bearer token writes and commits a `TOKEN_REJECTED` row with PyJWT's error text (`accounts/learners.py:150`). The `security_events` table has no retention.
- `POST /feedback` accepts unlimited notes from visitors. `client: dict[str, Any]` has no size or shape limit, and nothing caps the request body (uvicorn doesn't).
- Fix:
  - Rate limits (S1).
  - A body-size cap at the proxy or in middleware.
  - `max_length` on request fields.
  - A typed `client` model.
  - Retention for `security_events`.
  - Aggregate repeated rejections from one IP.

### S9. Any account's sign-in claims orphaned maps (Low)

- `Learners.sign_in` (`accounts/learners.py:109`) moves **every** `owner_id IS NULL` map to whoever signs in, on every sign-in. Today orphans only exist from before accounts, but in prod the first stranger to sign in would get them.
- Fix: a one-off migration or CLI (assign to an email) and remove the claim from the request path.

### S10. Ownership checks rely on each caller remembering them (Low; correct today)

OWASP A01.

- `Repository.lesson()` and `.assessment()` fetch without an owner. Each caller must follow up with `_map(row.curriculum_id)`. All current callers do (verified: `_read`, `advance`, `resources`, `_open`).
- `set_ids(lesson_id=...)` tags the audit context before the ownership check.
- Test gap: `test_maps_are_private_to_their_learner` uses a **visitor** as the stranger, which `owner is None` short-circuits. No test uses a second real learner, and assessments, resources, advance, more, history, settings, approve and questions aren't covered.
- Fix:
  - Owner-scoped repository methods that join `curricula` (A2).
  - A parametrized test that sends every route another _learner's_ ids.

### S11. Full-context feedback stores ids it never checked (Low)

- `Feedback.submit` stores `curriculum_id` and `lesson_id` from the client before any ownership check (`learning/feedback.py:41`). `review note` then pulls _that_ map's audit timeline. Only operators see it, but the record's integrity suffers.
- Fix: keep the ids only when the snapshot's ownership check passes.

### S12. Unverified email used as an operator key (Low)

- The realm has `verifyEmail: false`. The email from the token is stored, and `app.llm.assign set <email>` targets a learner by it.
- Fix: verify emails in prod (Cognito), and never key a privileged action on email alone.

### S13. Dev compose and images (Low now; blocks deploy)

- Postgres (`app`/`app`), Keycloak, the backend and Vite listen on **all interfaces** (`"5432:5432"` etc.), so they're reachable from the LAN. Bind to `127.0.0.1:`.
- The images are dev-only:
  - they run as root
  - `npm install` instead of `npm ci`
  - `uv sync` without `--locked`
  - dev dependencies baked in
  - `--reload`
  - migrations run on start (A9)
- Stage 2 needs multi-stage prod images: non-root, a locked install, and a static frontend build.

### S14. Dependency pinning and scanning (Low)

OWASP A06 / A08.

- `pyproject.toml` uses `>=`. `uv.lock` pins, but `uv sync` without `--locked` can re-resolve.
- The frontend uses `^` ranges (react, vite, router, d3), and `npm install` lets the lock drift. ENGINEERING_STYLE says to pin.
- Nothing scans for vulnerabilities.
- Fix: `uv sync --locked`, `npm ci`, exact versions, plus pip-audit and `npm audit` in CI, and Dependabot or Renovate.

### S15. Citation URLs are not scheme-checked (Low)

- `Citations.tsx:25` renders `source.url` from web-search results as `href`. React doesn't block `javascript:` URLs. The source is Anthropic's search tool, so the risk is low, but `ModelLinks` already checks for http(s).
- Fix: one shared `safe_url()` applied to every link the backend returns.

### OWASP Top 10 (2021) at a glance

| Category                           | Status                                                                                                                                                                 |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A01 Broken Access Control          | Good: owner-scoped, 404 not 403. Gaps: S9, S10, S11                                                                                                                    |
| A02 Cryptographic Failures         | OK: the anonymous token is 256-bit random, stored as SHA-256. Gaps: `cookie_secure` defaults to false, no HSTS (S3, A6)                                                |
| A03 Injection                      | SQL: parameterized everywhere. XSS: none found (no `dangerouslySetInnerHTML`). Prompt injection: S5                                                                    |
| A04 Insecure Design                | S1, S2                                                                                                                                                                 |
| A05 Security Misconfiguration      | S3, S6, S13                                                                                                                                                            |
| A06 Vulnerable Components          | S14                                                                                                                                                                    |
| A07 Identification & Auth Failures | Good: RS256 only, iss/exp/iat/sub required, client claim checked, `token_use` checked, no password handling. `verify_aud=False` is justified by the client-claim check |
| A08 Software & Data Integrity      | No CI, and lockfiles aren't enforced (A1, S14)                                                                                                                         |
| A09 Logging & Monitoring           | Good security log. Gaps: B1, B2, S8, no alerting                                                                                                                       |
| A10 SSRF                           | OK: no user-controlled outbound URLs. Web search runs at Anthropic; base URLs are operator config                                                                      |

---

## Architecture

### Strengths (keep)

- A pure, deterministic engine that callers pass `now` into. Dependencies point one way: api → learning → engine / tutor.
- Design-for-alternatives done consistently: `StructuredLLM`, `Researcher`, `IdentityProvider`, `UsagePolicy`, `PaymentProvider`, `LoadGauge`, branch and verification policies, `LinkStrategy`.
- Use cases over a `Repository`. No ORM rows reach the API. A per-request `MapContext`.
- Concurrency handled on purpose: no transaction is open during a model call, optimistic locking with `SELECT ... FOR UPDATE`, partial unique indexes, and the generation heartbeat.
- A typed contract: frontend types are generated from OpenAPI, and `check:api` catches drift.
- Debuggability: the audit trail, the review CLI, feedback with chosen context, and the decision log.

### A1. Add CI (High value for onboarding)

- Every check is manual today. Add `.github/workflows/ci.yml` (Drew pushes it) that runs the Docker checks: ruff, pyright, pytest, tsc, eslint, vitest, `check:api`, and e2e on the fake model.
- Add pre-commit hooks for ruff and eslint.

### A2. Make ownership structural

- Today the repository takes `owner` as a parameter on some methods and not others. Give each request an `OwnedRepository(owner)` (or methods like `lesson_for(owner, id)`) so the API path has no unscoped lookup. A future endpoint then can't forget the check (S10).

### A3. One request context, not scattered contextvars

- The audit level, request id and curriculum id are set from several places (middleware, dependency, `_map`, background jobs). B1 and B2 show how fragile that is.
- Fix: the middleware creates one mutable `RequestContext` and dependencies fill it in. Background jobs get it passed explicitly, as they partly do now.

### A4. A `JobQueue` interface now, before the real queue

- Routes call FastAPI `BackgroundTasks` directly (`routes.py:59, 73, 137`). A restart loses reassessment silently, and generation only recovers through the heartbeat.
- Fix: put a `JobQueue` Protocol with an in-process implementation in place now, so Stage 2's SQS or worker (D18) swaps in without touching routes. It's the same pattern the project already uses.

### A5. Cost as a first-class concern

- Pair `MeteredLLM` (S1) with a usage report next to `load_report`, covering cost per lesson, per profile and per learner. That's what the D32 profile trials need to judge results.

### A6. Settings grouped and environment-aware

- `Settings` is a flat list of about 30 fields. Group them by concern (LLM, auth, audit, limits) and add `environment: dev | prod`. In prod, force safe defaults (`cookie_secure`, docs off, trusted hosts) and **refuse to start** on unsafe combinations: `auth_provider=none`, `llm_provider=fake`, an insecure cookie.

### A7. Frontend structure

- `LearnView.tsx` (578 lines) mixes data fetching, polling, state machine and rendering. Split it into hooks (`useCurriculum`, `useLesson`) and presentational parts.
- `styles.css` is one 1,113-line file. Split it per component, or use CSS Modules.
- Optional: TanStack Query (MIT) for caching, retries and polling instead of hand-written `setInterval`.

### A8. Onboarding docs

- The README is 9 lines. The 380-line decision log explains _why_ but not _how the code flows_.
- Add `docs/ARCHITECTURE.md` with:
  - a layer diagram
  - one request traced end to end (`POST /lessons/{id}/reply`: deps → use case → engine → tutor → write)
  - checklists for "add an LLM task / a policy / an endpoint / a migration"
  - a glossary: standing, focus, probe, retrieval, verify, gauge zone, parked question
  - user mermaid diagrams where relevant
- Code comments cite "code review #5", "dev note #94" and "feedback #3", which no reader of the repo can look up. Link them to TECH_SPEC sections instead, or drop the numbers.

### A9. Migrations on container start

- `alembic upgrade head && uvicorn` is fine in dev. With more than one replica it races. In prod, run migrations as a separate one-off task before rollout.

### A10. Test gaps

229 tests, good coverage of engine and flows. Add:

- a cross-learner authorization matrix (S10)
- audit tests with the default level OFF (B1, B2)
- an assertion that Standard records no learner text (S7)
- coverage reporting in CI

### A11. Error codes, not message strings

- Domain exceptions carry learner-facing English that goes straight to `detail`. Use codes plus `wording.py` (as `WhyCode` already does). That fixes S6 and makes i18n possible later.

---

## Resolution (2026-10-18)

Recorded as TECH_SPEC D35; the deployment items as D44 ([AWS security review](2026-10-18-aws-security-review.md)).

| # | Status | What changed |
|---|---|---|
| B1, B2 | Fixed | One request context reaches REQUEST events and unexpected 500s; tests run with the recorder off by default, as in production. |
| B3, B4 | Fixed | Polling a map no longer writes; reads only read. |
| B5 | Fixed | One model-calling request per learner at a time. |
| B6 | Fixed | Idle anonymous learners are purged after 90 days; e2e tests have their own database. |
| S1 | Fixed | Every model call is metered; daily caps per learner and for the whole app. |
| S2 | Fixed | One model-calling request per learner, writes limited per address, client timeouts. |
| S3 | Fixed | Security headers on API responses, API docs off in prod; CloudFront's CSP at deployment (D44). |
| S4 | Accepted | Tokens stay in localStorage: short-lived, rotated, behind a strict CSP. |
| S5 | Partly | Learner and derived text fenced as untrusted, with a data rule in every prompt. Moderating model output is still open (D36). |
| S6 | Fixed | Errors are codes, phrased in `api/wording.py`. |
| S7 | Fixed | Standard detail keeps no topic or paraphrase of the learner. |
| S8 | Fixed | Body and field size caps; rejected tokens logged at most once a minute; `last_seen_at` daily. |
| S9, S12 | Fixed | Orphaned maps are claimed by an operator command that takes learner ids. |
| S10, S11 | Fixed | The repository is built for one owner; feedback keeps ids only once ownership is checked. |
| S13 | Fixed | Ports on localhost; production images are multi-stage and non-root (D44). |
| S14 | Fixed | Exact versions, locked installs, pip-audit and npm audit in CI. |
| S15 | Fixed | Links checked to be http(s), in the API and the UI. |
| A1, A10 | Done | CI with every check, an 85% coverage floor, a cross-learner test and e2e; a pre-commit hook. |
| A2, A3, A4, A5, A6, A11 | Done | As proposed (D35). |
| A7 | Done | Hooks and per-component styles. |
| A8 | Done | `docs/developer/`, starting at `architecture.md`. |
| A9 | Done differently | Production migrates before the server starts, under a database lock (`app.migrate`), so replicas can't race. |
