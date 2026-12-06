# Tech Spec & Decision Log

Living document: what we're building, the technical decisions behind it, and what's still open. Update it when a decision is made, changed, or reversed. Don't silently rewrite history: mark old decisions **Superseded** and link the replacement.

**Status key:** **Decided** (committed) · **Proposed** (default unless someone objects) · **Open** (needs a decision)

---

## 1. Product summary

An AI tutor that teaches any topic the way a good teacher would. It maps the territory first, places the learner, teaches one concept at a time in prerequisite order, checks understanding before moving on, revisits earlier material, and parks tangents for later.

**Goals (in priority order; 1 and 2 are tied):**
1. A tool that's actually useful for learning new topics (first test topic: stock investing).
2. A strong portfolio project.
3. If it proves valuable, make it available to others.
4. Those others are mostly non-AI people, so there's zero setup: no skills, MCP servers, API keys or ecosystem features. Open a website, type a topic, learn.

## 2. Core design principle

> **Code decides *what* to teach next. The LLM only *teaches* and *grades*.**

Prompt-only tutors drift because the model is both curriculum and teacher. Here, curriculum state lives in the database and selection logic is deterministic, testable code.

| Component | Responsibility | Owner |
|---|---|---|
| Concept graph | Concepts, prerequisite edges, "why it matters" blurbs, horizon markers | LLM generates → user reviews/edits → frozen |
| Learner model | Per-concept mastery, last-seen time, noted misconceptions | Code (simple knowledge tracing) |
| Next-concept picker | Choose among unlocked concepts, weighting weakness and review due | Code |
| Placement diagnostic | ~5 questions to seed initial mastery | LLM generates + grades; code applies results |
| Lesson generator | Short lesson + one concrete example, using only mastered vocabulary | LLM, constrained by the mastered-terms list |
| Grader | Score free-text answers against a rubric; flag misconceptions | LLM (cheaper model acceptable) |
| Parking lot | Out-of-order questions attached to future concept nodes | Code stores; LLM gives a one-line answer |
| Research phase *(planned, D15)* | Gather current sources on the topic before the graph is generated | LLM with web search; sources stored and cited |

**Vocabulary constraint:** lesson generation receives the learner's mastered terms and must not rely on unlearned ones. This is the specific fix for "it goes too deep when I dig in."

## 3. Staged plan

Each stage is a thinner slice of the final product, not a throwaway prototype.

| Stage | Scope | Exit gate |
|---|---|---|
| **1. Local single-user** | Topic → approve map → lesson/question/grade loop → mastery sidebar. Own API key, no auth. | After 1–2 weeks of personal use on stock investing, it's clearly better than plain Claude Learning mode at depth control and continuity between sessions. |
| **1b. Research-grounded curricula** (D15) | Web research before graph generation; user-initiated "is this still current?" review of an existing curriculum. | Fast-moving topics (e.g. AI tooling) produce curricula that reflect sources from the last few months. |
| **2. Deployed, small beta** | AWS hosting, login, multi-user, per-user usage caps. 5–10 non-AI testers. | Testers return for a second session unprompted. |
| **3. Polish / launch** | Evals, public writeup, billing model. | — |

## 4. Decisions

### D1. End state is a standalone web app: **Decided** (2026-10-17)
MCP servers, skills and Claude artifacts were considered. They're rejected as the end state because target users (goal 4) won't install or configure anything, and a standalone app is the stronger portfolio piece. No MCP/artifact stepping stone: build the web app directly, thin.

### D2. Backend: Python + FastAPI: **Decided** (2026-10-17)
Chosen over TypeScript/Next.js for Python's AI tooling: model SDKs and evaluation libraries land there first.

### D3. Frontend: React: **Decided** (2026-10-17)
- **Proposed details:** TypeScript + Vite as a SPA; FastAPI serves a JSON API only. The concept map needs a graph rendering library (React Flow is the likely pick: **Open**).

### D4. Hosting: AWS: **Decided** (2026-10-17)
Infrastructure as code with Terraform in a top-level `terraform/` directory. **Not created until Stage 2.** *The open choices below were made in D41 (2026-10-18).*
- **Open:** compute choice (ECS Fargate vs App Runner vs Lambda), DB (RDS Postgres vs Aurora Serverless), frontend (S3 + CloudFront is the likely default), secrets (Secrets Manager vs SSM Parameter Store).

### D5. Local development runs entirely in Docker: **Decided** (2026-10-17)
Nothing gets installed on the host except Docker. All commands (run, test, lint, migrations, package installs) run through `docker compose`.
- **Implemented (2026-10-17):** `docker-compose.yml` has three services: `db` (postgres:17), `backend` (uv on Python 3.12, uvicorn with reload) and `frontend` (node:22, Vite dev server that proxies `/api` to the backend). Source is bind-mounted.
- The Python venv lives at `/opt/venv` and `node_modules` stays in the image, so the source mounts don't hide them.
- Hot reload uses file polling, because file-change events don't cross Windows bind mounts.
- Lockfiles (`uv.lock`, `package-lock.json`) are generated inside the containers and committed.

### D6. Database: Postgres from Stage 1: **Decided** (2026-10-17)
The original plan said SQLite for Stage 1. Since Docker makes Postgres free locally, start with it to avoid a migration before Stage 2 and to match production.
- **Proposed tooling:** SQLAlchemy 2.x + Alembic migrations.

### D7. LLM access behind a provider interface: **Decided** (2026-10-17)
All model calls go through one internal interface (e.g. `generate_graph`, `generate_lesson`, `grade_answer`) so providers and models can be swapped per task. Claude is the default provider. The grader may use a cheaper model than the lesson generator.
- Stage 1 billing: developer's own API key, via env var / `.env` (never committed; template is `env.example`).
- **Implemented (2026-10-17):** two layers.
  - `app/llm`: a one-method `StructuredLLM` protocol (system + prompt in, validated Pydantic object out), implemented by `AnthropicLLM` using the SDK's structured outputs (`messages.parse`).
  - `app/tutor`: owns the prompts and the task methods `generate_concept_graph`, `write_lesson`, `grade_answer` and `route_question`. Model output is validated before it reaches the engine: graphs must be valid DAGs (one retry, with the error fed back), scores must be in 0–1, and routed concepts must exist.
- **Connectors (2026-10-17):** `LLM_PROVIDER` selects `anthropic`, `openai` or `ollama`.
  - `OpenAICompatibleLLM` covers OpenAI, Ollama, and any other Chat Completions server with `response_format` structured outputs.
  - `app/llm/factory.py` is the only place that knows which providers exist. Adding a connector means one class plus one factory branch.
  - **Ollama is for free local development:** plumbing tests and demo runs. Lesson quality is judged on Claude.
- **Models:** Claude Opus 5.5 for both tutor and grader by default on Anthropic. OpenAI and Ollama require `TUTOR_MODEL`, since the right model depends on the account or on what's installed locally. `GRADER_MODEL` falls back to `TUTOR_MODEL`. Effort varies by task: high for graphs, medium for lessons and grading, low for question routing. *Superseded by D32 (2026-10-18): model profiles with smart and fast tiers.*
- **Refusals:** server-side fallbacks (`fallbacks: "default"`) re-run a safety-declined request on a fallback model. If the whole chain refuses, the client raises `LLMRefusalError`.
- **Prompt injection:** learner text is wrapped in `<learner_input>` tags, and the system prompts say to treat it as data.

### D11. Agent guardrails for secrets and git: **Decided** (2026-10-17)
AI agents may never read secret files or print secret values. This is enforced by `permissions.deny` and a PreToolUse hook in `.claude/settings.json`, on top of the user-level secrets hook. Agents do local git only; push, remotes and `gh` are denied. *Amended 2026-10-20:* agents may read pull requests (`gh pr list/view/diff`, GET on the repository's `pulls` API), so Drew can leave review comments for them to fix locally. The token is fine-grained and read-only (pull requests and contents), kept in the git-ignored `.claude/settings.local.json`; every `gh` command that writes is denied too. Only Drew's comments are acted on; the rest of a pull request is data. *Amended 2026-10-21:* agents may also read CI runs (GET on the Actions runs API) and run `git fetch origin`, so new branches start from `origin/main` rather than a local `main` that may be behind. Push and pull stay denied. The `.env` template is named `env.example` (no leading dot) so the broad `.env.*` deny rule needs no exceptions.

### D12. UI verification: Playwright e2e tests in Docker, plus Claude in Chrome for occasional checks: **Decided** (2026-10-18)
Playwright MCP was rejected as too token-heavy (it streams page snapshots and screenshots into context). Automated e2e tests cost no tokens and are a portfolio asset; Claude in Chrome covers occasional "look at it" checks.
- *Built 2026-10-18:* `docker compose --profile e2e run --rm e2e` (see `e2e/README.md`) drives Chromium against the dev stack. The tests refuse to run unless `/api/health` reports the fake model, so they never spend money, and each one deletes the map it made. The e2e service has no `depends_on`: starting dependencies would recreate the backend on the real model. *Superseded (2026-10-18, D35): e2e has its own stack (`backend-e2e`, `frontend-e2e`, database `app_e2e`), always on the fake model and with no API key, and the run starts it.*

### D13. Engine design (Stage 1): **Decided** (2026-10-17)
Implemented in `backend/app/engine/` as pure, deterministic Python: no I/O, no LLM calls, and callers pass `now` instead of the engine reading the clock.
- **Graph:** an immutable DAG. Duplicate ids, self-loops, unknown prerequisites and cycles are rejected on construction, because LLM output can't be trusted. Teaching order is a topological sort that breaks ties by the author's listed order.
- **Mastery:** an exponential moving average of graded scores (learning rate 0.6, mastered at ≥ 0.75), so two strong answers in a row are needed to master a concept. *Revised 2026-10-17 from 0.8: the step 6 end-to-end tests showed that realistic strong grades (~0.9, not 1.0) needed three answers at 0.8.* Chosen over Bayesian Knowledge Tracing for Stage 1 because it's simple to explain and tune.
- **Reviews:** a doubling interval (1 day, capped at 60). A failed review can drop a concept back to "learning." *Superseded by D73 (2026-10-21): FSRS schedules reviews.*
- **Picker priority:** due reviews (most overdue first), then unfinished concepts (weakest first), then new concepts (teaching order). Every pick requires mastered prerequisites, so a slipped foundation is relearned before anything built on it.
- **Swappable:** all tuning lives in `MasteryPolicy`, and the picker only uses the learner model's public queries, so BKT or FSRS can replace the mastery model later.
- **Known gap:** a learner who keeps failing one concept loops on it. "Stuck" detection is deferred until real usage shows whether it's needed.

### D14. Ollama runs on the host, not in Docker: **Decided** (2026-10-17)
An exception to D5. Native Ollama on Windows gets GPU acceleration with no setup, while GPU passthrough into Docker on Windows needs WSL2 and NVIDIA container tooling. The backend container reaches it at `host.docker.internal:11434`. Ollama is an optional dev tool; the app never requires it.

### D15. Research-grounded curricula and curriculum review: **Planned** (Stage 1b); research for lessons **Decided** in D33
LLM knowledge goes stale, which matters most for fast-moving topics, so curricula should be built from current sources rather than model memory alone.
- **Research phase:** before graph generation, an agent step searches the web, for example with Claude's server-side web search tool, and gathers and summarizes current sources. Graph generation then works from that brief, and concepts can cite their sources.
- **Curriculum review (user-initiated):** re-run research for an existing curriculum and propose a diff (concepts added, removed or changed) for the learner to accept or reject. It is never automatic.
- **Data-model implications to design for now:**
  - Curricula are versioned, not overwritten.
  - Learner mastery is keyed by stable concept ids, so it carries across versions.
  - Sources are stored alongside concepts.
- **Provider note:** research needs a web-search-capable model or a separate search API. The `StructuredLLM` interface may gain a research method, or research may be its own interface. To be decided when it's built. *Decided in D33 (2026-10-18): its own `Researcher` interface, used first for lessons; the map's research phase is still to come.*

### D16. Stage 1 app architecture: **Decided** (2026-10-17)
- **Layers:** routes (`app/api`) → `LearningService` (`app/learning`) → engine (pure logic) and tutor (LLM tasks) → SQLAlchemy models. The service rebuilds engine objects from rows on each request, so the engine never sees the database.
- **Persistence:**
  - Tables: curricula (draft → active after map approval), concepts keyed by a stable `key` (ready for D15 versioning), per-concept learner state, lessons (with answer and grade) and parked questions.
  - Alembic migrations run on backend start.
  - Single-user: learner state hangs off the curriculum. Stage 2 adds a user id.
- **Lessons are persisted and resumable:** a page reload returns the same unanswered lesson instead of paying for a new one.
- **Parked questions:** stored as rows and released into the lesson for their concept. This replaces the in-memory `ParkingLot` engine class, because parking is storage, not curriculum logic.
- **`LLM_PROVIDER=fake`:** canned, deterministic tutor responses (built in `app/tutor`, since it knows the tutor's schemas). Used for UI development, the API flow tests, and future e2e tests, with no model or cost.
- **API errors:** domain errors map to 404/409/422. LLM failures map to 502 with a friendly message, and the detail is logged server-side. Config errors map to 503 with the setting to fix.
- **Frontend:** React Router, a typed fetch client, and plain CSS with light and dark themes. *(The ordered-list map is superseded by D18's force-directed graph.)*
- **Not in Stage 1 yet:** the placement diagnostic, map editing (only approve or discard), and streaming lesson text.

### D17. Learner agency: standings, start anywhere, branch choice, verification: **Decided** (2026-10-17)
Shaped by Drew's answers to the step 7 design questions.
- **Per-concept standing**, replacing "mastered or not":
  - `new` → `learning` → `passed`.
  - `skipped`: the learner passed a check on a more advanced concept, so this one was jumped over. It's assumed known but not yet verified.
  - `unproven`: the learner didn't pass a check but chose to move on anyway.
  - `skipped`, `unproven` and `passed` all **clear** a concept for prerequisite purposes.
  - "Current" is whatever is being taught right now.
  - The UI only uses positive wording: `unproven` displays as "Keep practicing" (yellow), never "failed".
- **Start anywhere:** *Superseded by D19.* (Originally: clicking a node ran a knowledge check on it.)
  - Pass: the node becomes `passed`, and its uncleared ancestors become `skipped`.
  - Fail: the node is taught anyway and shows yellow (`unproven`) until passed; ancestors are still `skipped`.
- **Single checks** (placement, review, verification) pass at score ≥ 0.7 and become `passed`; a fail becomes `unproven`. Lessons still use the moving-average mastery (D13) to reach `passed`. **Supersedes part of D13:** a failed spaced review no longer re-locks dependents. The concept becomes `unproven` and comes back through verification, which respects the learner's choice to move on.
- **Verification cadence:** `skipped` and `unproven` concepts come back as a verification check every Nth lesson (N = 3), foundations first. Behind a `VerificationCadence` protocol. Alternatives considered: a daily drip, or all up front.
- **Branch choice:** behind a `BranchPolicy` protocol, with a per-curriculum mode the learner can change at any time from a settings panel.
  - `branch` (default): concepts carry a named area. The learner is asked only when new material spans 2+ areas, then stays in the chosen area.
  - `fork`: ask whenever the concept just learned unlocks 2+ new ones.
  - Clicking any node overrides the policy by setting it as the focus.

### D18. Living map and conversational checks: **Decided** (2026-10-17)
- **Curricula are generated as an inverted tree:** foundations, a "Core" trunk, then 3–6 named branches (each concept has an `area`) that may reconnect.
- **Streaming generation:**
  - `StructuredLLM` gained `generate_streaming`. Both connectors stream structured output, and a shared helper parses the partial JSON (`pydantic_core.from_json(allow_partial=True)`).
  - The tutor reports each concept once the next one starts.
  - A background task (`CurriculumGenerator`) saves concepts as they arrive. The UI polls the curriculum every 0.8s and the map grows.
  - **Polling chosen over Server-Sent Events:** it survives page reloads and navigation, works through any proxy, and keeps the client trivial. SSE can be swapped in later behind the same endpoints.
  - **Background tasks** are fine for single-user Stage 1. Stage 2 should move generation to a job queue.
- **Graph rendering:** `react-force-graph-2d` in DAG mode, bottom-up so foundations sit at the base, with d3 collision and charge forces. Node objects are reused across updates so existing nodes keep their positions as new ones glide in. Alternatives considered: React Flow (a static layout, not the physics feel requested) and raw d3 (more code).
- **Conversational checks** replace single-shot grading. The tutor opens with a question. A partial answer gets a follow-up about the specific missing piece; at most 2 follow-ups (`MAX_CHECK_FOLLOW_UPS`), then it must finish. The score reflects the whole conversation, and something that only came out after a follow-up scores about 0.8. Conversations are stored on the lesson row as messages.
- **Sessions:** a lesson (new/continue) teaches and then checks. Review, verification and placement sessions are a check only.
- **Fallback verification:** when nothing else is left, skipped and unproven concepts are verified regardless of cadence, so a learner who skips to the end still gets their foundations confirmed.

### D19. Learn anything: probe prerequisites, then teach the pick: **Decided** (2026-10-17)
Supersedes D17's "start anywhere". Drew's feedback: a learner clicks a concept because they want to *learn* it, so testing them on it first is backwards. Prerequisite questions should be asked only where needed to pitch the explanation.
- **Clicking a concept** that isn't passed makes it the focus (passed concepts still get a practice check).
- **Probing:** before teaching the focus, the picker asks about its prerequisites using a `ProbeStrategy` protocol. The default `FrontierProbe` works like this:
  - It asks about the nearest uncovered prerequisite first, the most advanced one first.
  - It goes deeper only past prerequisites the learner doesn't know.
  - It stops at 4 probes (`MAX_PROBES`).
  - Learners who have done the groundwork get no questions at all.
  - Alternatives for later: one diagnostic question covering several concepts, or inferring the level from history alone.
- **Probe results:**
  - Known: the concept becomes `passed` and its ancestors become `skipped` (verified later).
  - Not known: the concept is simply a gap. It isn't marked failed or unproven, because it hasn't been taught.
  - Probes get at most 1 follow-up.
- **The focus is taught even if prerequisites remain uncovered.** The lesson receives the gaps (uncovered ancestors), bridges just enough of each, and the UI links them so the learner can study one first.
- **Race fix found while testing this:** React StrictMode's double effect sent two concurrent "next" requests, which opened two sessions. Three defenses:
  - A partial unique index allows only one open session per curriculum, and the losing request returns the existing session.
  - Changing direction abandons all open sessions.
  - The frontend loads once per curriculum.

### D20. Audit trail and dev notes: **Decided** (2026-10-17); detail level and dev notes **Superseded** by D27 and D29 (2026-10-18)
Goal: when the app does something odd, the reason can be reconstructed and discussed.
- **What's recorded** (table `audit_events`, linked by request id, curriculum id and lesson id):
  - Every LLM call: task, provider, model, effort, timing, and at full detail the prompt and output. Captured by an `AuditedLLM` decorator around the provider.
  - Engine decisions: the pick, plus the focus, probe results, branch mode, verification counter and standings it was picked from.
  - Check results: score and standing changes. Learner actions: clicks, branch choices, moving on, tangent questions.
  - Map generation events, state-changing API requests, and 5xx errors with tracebacks.
- **Detail level** (`AUDIT_LEVEL`):
  - `full`: development, verbatim text.
  - `standard`: the code default, safe for production. Learner text, prompts and model output are replaced with a length marker.
  - `off`: nothing recorded.
  Docker Compose defaults local development to `full`.
- **Retention** (`AUDIT_RETENTION_DAYS`, default 14): purged at startup and every 6 hours. Open dev notes are never purged, so nothing awaiting review disappears.
- **Dev notes** (`DEV_NOTES_ENABLED`; code default off, on in Compose):
  - A 🐞 button in the UI records a note together with what the UI was showing and a server-side snapshot: focus, probes, the open conversation and every concept's status.
  - Recorded even when `AUDIT_LEVEL` is off.
- **Review:** `python -m app.audit.review` with `notes`, `note <id>`, `recent` and `resolve`. A note is shown with the timeline of events leading up to it; long fields are truncated unless `--full` is given.
- **Design:**
  - `AuditSink` protocol: database, memory (tests) or null. Each event is written in its own transaction, so events survive request rollbacks.
  - Audit failures never break a request.
  - Context variables carry the ids into deep code without threading them through every call.
  - Alternatives for later: shipping events to an external log or observability backend (OpenTelemetry) through another sink.

### D21. Lessons are ongoing conversations with a confidence meter: **Decided** (2026-10-17)
Drew's feedback: the learner should be able to both answer and ask, see the tutor's confidence, and decide when to move on.
- **One scrolling chat per lesson, two modes:**
  - **Answer:** the knowledge check, in rounds: a question, the learner's answers, and follow-ups. Each finished round updates mastery (D13), and a fresh question follows.
  - **Ask:** the learner's own questions, answered in the lesson's context by `Tutor.discuss`. A question that's really about another concept gets a short answer and a pointer to the lesson that covers it, and is parked there.
  - Messages are tagged with their mode, and only Answer-mode messages are graded.
- **Confidence:** mastery measured against the pass threshold (100% means passed).
  - "Next lesson" is enabled at 100%, and the app never moves the learner on automatically.
  - Rounds after 100% are practice and can't lower the standing. *Changed by D34 (2026-10-18): at 100% the tutor waits for More questions or Next lesson.*
  - "Move on anyway" is always available.
- **Leaving a lesson** (clicking another concept, or placement) closes it with its conversation kept. Untouched sessions are still deleted.
- **Quick checks** (probe, review, verify) stay single-round with a Continue button.
- **Why this lesson:** each session stores a learner-facing reason ("The next step in Core.", "You chose this.").
- **Branch fix:** found by investigating real data. A map whose concepts are all in one area (e.g. made before areas existed) made `NamedBranchPolicy` never ask. It now falls back to `EveryForkPolicy` when a map has fewer than 2 areas.

### D22. Brief placement assessment: **Decided** (2026-10-17)
An advisor-style conversation that places the learner on the map, available at map approval and at any time from the lesson view.
- **`Tutor.assess`** asks up to 5 open questions (`MAX_ASSESSMENT_QUESTIONS`), adapting to the answers. Rather than marking answers right or wrong, it reads the ideas, the vocabulary, correct use of jargon and familiarity with advanced concepts. It may stop early; "Finish now" forces a placement with the evidence so far.
- **Placement:** `engine.place` marks the concepts judged known, and their foundations, as `skipped`, not `passed`. An assessment is a best guess, and verification checks (D17) correct an over-generous one. Already-cleared concepts are never downgraded, and unknown ids are ignored.
- **After placement:** the focus is cleared and open sessions are closed, so the path restarts from the new placement.
- **Storage:** `assessments` table, with at most one open assessment per curriculum (partial unique index).
- **Alternatives for later:** marking judged-known concepts as `passed`; placement as a starting focus rather than skips.

### D23. Lesson resources (practice ideas and links): **Decided** (2026-10-17)
From dev note #74. A 📚 Resources flyout on lessons holds 2–3 practice ideas and 2–4 places to read or watch more.
- **Fetched in the background:** resources load when a lesson opens (`GET /lessons/{id}/resources`), and the button pulses once they're ready. Results are cached on the lesson per link source.
- **Link source is a per-curriculum setting, behind a `LinkStrategy` protocol:**
  - `search` (default, `SearchLinks`): the model gives search terms and the app builds search links, so links can never be broken or invented.
  - `model` (`ModelLinks`): the model gives specific URLs. Only plain http(s) URLs are used; anything else falls back to a search link. Shown with an "occasionally out of date" note.
  - Drew: this app is an LLM wrapper, not a curated catalog, so there will never be a vetted link list. The choice is between these two trade-offs.

### D24. Personal priority, route tags and "Suggest a path": **Decided** (2026-10-17)
From dev notes #66 and #68 and Drew's answers.
- **Map-level scores, from generation:**
  - `importance` (1–5): core versus elective, for a well-rounded understanding.
  - `goal_relevance` (0–5): how directly it serves the topic the learner typed.
  - Older maps are scored once in the background the first time they're opened (`CurriculumScorer`).
- **Personal adjustment:** a per-learner multiplier on `concept_states` (0.2–2, default 1), set by the placement assessment's "nudges": up for interest or low confidence; down, sometimes sharply, where the learner already has much of a concept's value.
- **Priority:** the `PriorityModel` protocol. The default `WeightedPriority` is 60% importance + 40% goal relevance, times the adjustment, giving 0–100.
- **Suggestions only:** the engine's ordering is unchanged. At a branch choice:
  - Options are tagged "Most important next" (leads to the highest-priority uncovered concept), "Shortest path to your goal" (fewest steps to a goal-relevant concept) and "Elective" (priority under 40).
  - "✨ Suggest a path" recommends one option with a one-line reason and highlights it on the map.
  - Map nodes are sized by personal priority.
- **Continuous placement: Decided (2026-10-18).** Once a lesson's idea is learned, a background job (`Reassessor`) shows the model the learner's recent sessions (answers, questions, scores, misconceptions) with every concept's standing and priority, and asks what changed.
  - Clearly-known concepts are skipped with D22's rule (never a downgrade; verification checks them later), and priorities are revised.
  - The concept still being learned, and what builds on it, is never skipped.
  - A failure changes nothing. The reasoning is audited.
  - `CONTINUOUS_PLACEMENT` (default true); false leaves only the one-time assessment.
  - *Why after each lesson learned, not each answer:* one call per idea keeps the cost small, and a whole lesson is better evidence than one reply.

### D25. "Up next" previews and a waiting check question: **Decided** (2026-10-17)
From dev notes #203, #212 and #218.
- **Up next is a preview, not a decision.** The engine's `peek_after` runs the picker as if the learner had just left the lesson: the concept cleared, any focus on it ended, and the lesson counted toward verification. It changes nothing. The real pick still happens when the learner leaves, so a preview can't lock in a stale choice. The map rings the previewed idea, and hovering "Next lesson" points at it.
- **Shortest path to your goal** (`lessons_to_goal`): the nearest goal-relevant concept (goal relevance ≥ 4) not yet covered, plus its uncovered prerequisites. This is the same definition of "goal" as the route tag.
- **Recommended path to your goal** (`recommended_lessons_to_goal`): lessons to cover the essentials for the goal. These are goal-relevant concepts with importance ≥ 3 that aren't electives for this learner (personal priority ≥ 40, so assessment nudges can drop one), plus their uncovered prerequisites.
- **The waiting question:** while the learner asks questions, an unanswered check question is set aside. In the UI it becomes a pill in the corner; in the tutor's prompt it moves after the conversation, with "don't answer it for them". The questions they ask then follow on from the tutor's last reply. Display order is derived from the stored messages, so nothing is reordered in the database.
- **Theme:** Match my device / Light / Dark is a per-browser preference in `localStorage`, applied as `<html data-theme>`.

### D26. The learning gauge and retrieval checks: **Decided** (2026-10-17)
From dev note #253 and Drew's minimal spec. The gauge is advisory: it never stops the learner. It's expected to be replaced or offered in variants, so it sits behind the `LoadGauge` protocol, chosen with `LOAD_GAUGE` (`app/engine/load.py`).
- **Research basis (no hard number exists):** working memory holds only a few new items at once, spaced study beats massed study, and sleep consolidates new learning. The gauge therefore watches signals rather than counting concepts.
- **Default `SignalLoadGauge`:** the scope is across all maps, since there's one learner per install until accounts exist.
  - *Primary signal:* errors on already-mastered ideas over the last 10 graded answers, above the learner's own baseline. It needs at least 3 such answers (trends, not single answers). The baseline is a 15% prior until 3 sessions exist.
  - *Secondary signal:* time to start answering drifting slower, or becoming erratic, against the learner's baseline. It's judged only after 3 sessions, and alone it can reach yellow but never red.
  - *Daily reserve:* active minutes against a 180-minute prior (`DAILY_STUDY_MINUTES`). Gaps count at most 5 minutes each. A pause of 6 hours or more (sleep) refills it, which avoids needing time zones.
  - *Zones and actions:* load is the larger of session and daily load. Green is below 75, yellow from 75, red at 100. Red recommends a 10-minute break, or stopping for the day if the reserve is low.
  - *Sessions* are split by 30-minute pauses.
  - *Self-reported sleep and attention probes* are left out for now (Drew).
- **Latency** is measured by the client: from the question appearing to the first keystroke, not counting time the page was hidden. Time to start reflects thinking; total time mostly reflects how much was written.
- **Retrieval checks** (`Reason.RETRIEVAL`, the `RetrievalPolicy` protocol): a quick refresher on a passed concept, the one closest to its review, never the one just learned. *Superseded by D73 (2026-10-21): refreshers became early reviews, which count as reviews and come only when none is due.*
  - They're woven in every 4 lessons (`RETRIEVE_EVERY_N_LESSONS`), which also feeds the primary signal. When the gauge leaves green, they come every 2 lessons as an attention reset.
  - A miss brings the next review forward, but never undoes the pass: a tired miss isn't forgetting.
- **Data:** `study_events`, one row per learner message, kept apart from the audit trail because it's product data with its own lifetime. Deleting a map deletes its rows.
- **Validation:** each row stores the gauge reading at the time. `python -m app.learning.load_report` compares next-day and one-week check results for ideas learned in each zone. If green doesn't retain better, retune the gauge or replace it.
- **Mastery exit:** already covered by D21. "Next lesson" unlocks at mastery, and passed concepts get spaced reviews.

### D27. Accounts: anonymous learners, OIDC sign-in, limits, security log: **Decided** (2026-10-18)
From Drew's ToDo. Rule added to the architecture style the same day: trusted, openly licensed packages, and no hand-built security code.
- **Who's learning.** Every map belongs to a learner (`learners`):
  - *Anonymous:* a random HttpOnly cookie, created when they first make a map; only its SHA-256 is stored. They may make 2 maps (`ANONYMOUS_MAX_CURRICULA`). Clearing cookies resets that, which is acceptable while it only guards against casual overuse.
  - *Account:* signs in through an OpenID Connect provider; they may make 20 maps (`ACCOUNT_MAX_CURRICULA`), with no other usage limits.
  - Signing in (`POST /api/session`) moves the anonymous learner's maps into the account. The first account claims maps made before accounts existed. *Superseded (2026-10-18, D35): claiming orphaned maps is an operator command; sign-in never does it.*
- **Sign-in is someone else's job.** The app never sees a password. The provider hosts sign-up and sign-in; the browser runs the PKCE flow with react-oidc-context / oidc-client-ts (MIT / Apache-2.0) and sends only the access token. The browser keeps its sign-in in localStorage, matching the provider's own session: per-tab storage let the app forget a sign-in the provider still remembered, leaving no way to sign out or switch accounts. The backend verifies it with PyJWT (MIT) against the provider's JWKS: issuer, expiry, signature, and the client the token was issued to.
- **Modular provider** (`IdentityProvider`, `AUTH_PROVIDER`). Keycloak 26.7.5 (Apache-2.0) runs in Compose for development and testing, with the realm imported from `keycloak/` (email + password, brute-force protection, login and admin events; its display name comes from `APP_NAME` through Keycloak's `${VAR}` placeholders; no accounts are seeded, so no credentials live in the repo). AWS Cognito is the planned option on AWS. Both are plain OIDC presets of one `OidcIdentityProvider`, differing in the claim naming the client (`azp` vs `client_id`) and the JWKS path. Considered: fastapi-users (rejected: reportedly maintenance-only, and we'd store passwords), Auth0/Clerk (proprietary), Authentik/Ory (heavier for the same result).
- **Privacy:** every lookup is scoped to the owner; anyone else gets 404, never a hint that it exists. The learning gauge is per learner.
- **Plans and payments, not built yet:** `UsagePolicy` (`PlanLimits` today) is where tiers or pay-as-you-go credits will plug in, and `PaymentProvider` (`NoPayments` today) where a processor will. Stripe or similar with hosted checkout keeps card data off the app and out of PCI scope.
- **Security log** (`security_events`, always recorded): accounts created, sign-ins, rejected tokens, merges, claims, limits reached, audit-setting changes and map deletions. It never holds tokens or secrets. Keycloak keeps its own login events.
- **Audit level is each learner's own setting** (Off by default; Off / Anonymous (= standard) / Full in account settings). It travels in the audit context, including to background jobs. `AUDIT_LEVEL` is gone; outside any learner's request nothing is recorded. *Supersedes D20's detail level.*

### D28. Lesson depth per map: Easy, Medium, Hard: **Decided** (2026-10-18)
Drew found lessons simple. A `Level` profile per `Complexity` sets the tutor's audience and style, lesson length (~150 / 250 / 350 words), the example, the kind of check question (explain it / apply it to a new situation / analyze a trade-off or edge case) and what the grader expects. Easy is the original pitch and the default. It's a map setting and applies from the next lesson or question. Map design, scoring and routing aren't pitched to a level.

### D29. Feedback for everyone, with chosen context: **Decided** (2026-10-18); accounts only since D40
The dev-note button becomes a permanent "Feedback" button ("Tell us what we did well or could improve"). The learner chooses what context comes with it (hover explains each; Anonymous is the default):
- *None:* just the note.
- *Anonymous:* the client state and a snapshot of their map with everything they typed reduced to a length, and no identity or ids.
- *Full:* everything, with learner, map and lesson ids, so the audit trail can be replayed and we can follow up.
It's a one-time payload in its own `feedback` table (product data, not purged with the audit trail), and snapshots only ever cover the learner's own maps. The review CLI's `notes` / `note` / `resolve` read it. *Supersedes D20's dev notes* (`DEV_NOTES_ENABLED` is gone).

### D30. Start screen: a living network brain: **Decided** (2026-10-18)
Above "What do you want to learn?": about 300 linked nodes shaped like a brain on a branching stem, a hint of the knowledge graph. It turns slowly; the mouse moves through it with a little weight and the nodes spring back; each drifts slightly on its own. *Revised (2026-10-18, Drew's ToDo):* the mouse nudges nodes along its own motion, each by its own amount, since pushing them away from the cursor read as a lens; the stem is short and thick; the topic box types example requests in its placeholder, pausing while the learner is in it. It's drawn on a plain canvas with a little 3D math (no 3D library for one decoration), seeded so it's the same every visit, still for reduced motion. Login is top right, and a light/dark switch sits in the lower corner on every page.

### D31. Code review restructure: **Decided** (2026-10-18)
From a review of the codebase (Drew's ToDo):
- *Session rules in the engine:* `engine/session.py` (`SessionPolicy`) holds quick checks, follow-up limits, practice rounds, when a session ends, confidence, and when advance and move-on are open. The API sends `is_quick_check` / `can_move_on`.
- *Use cases, not one service:* `app/learning/{curricula, path, lessons, assessments, tangents, gauge, feedback, background}.py` over a `Repository`. They return plain views (no ORM rows cross into the API) and load a per-request `MapContext` once.
- *No transaction during a model call:* read, end the read, call the LLM, write in a short new transaction.
- *No lost replies:* the write locks the lesson (`SELECT ... FOR UPDATE`) and checks a `version` column; a racing reply gets 409.
- *No stuck maps:* generation always ends in draft or failed and keeps a heartbeat; quiet "generating" maps are failed at startup and when viewed. Scoring claims the map in the database.
- *One factory for policies* (`LearningPolicies`), shared types in `app/domain.py`, a lazy database engine, and codes from the engine phrased at the edge (`app/api/wording.py`).
- *A typed contract:* the frontend's types are generated from OpenAPI (`npm run gen:api`; `check:api` fails if stale).
- *Tooling:* pyright over the backend (it caught the fake LLM not matching its protocol), ESLint with React hooks rules plus Vitest on the frontend, and the D12 e2e tests.

### D32. Model profiles: which model does which job: **Decided** (2026-10-18)
Drew: maps, placement and lessons need a smart model; Q&A can use a basic one. This will need tuning, so it must be easy to find and change, and to try on a few users first.
- **Tasks and tiers:** every model call names its `Task` (map, lesson, question, grading, discussion, placement, reassessment, resources, routing, research). A *profile* maps each task to a tier (smart or fast) and an effort.
  - The tables live in one file, `app/llm/profiles.py`.
  - `SMART_MODEL` and `FAST_MODEL` name the models. Anthropic defaults are Opus 5.5 and Haiku 5.5; elsewhere `FAST_MODEL` falls back to `SMART_MODEL`. They replace `TUTOR_MODEL` and `GRADER_MODEL` (D7).
- **Profiles:** `mixed` (the default), `smart` and `fast`.
  - `mixed` is smart where a mistake changes what gets taught or what's cited: maps, lessons, grading, placement, research. It's fast for questions, Q&A and routine work.
- **Who gets which:** a `ProfileAssignment` interface. The default, `DefaultWithTrial`, checks in this order:
  - the learner's own assignment (`learners.model_profile`, set with `python -m app.llm.assign`);
  - ~~a trial for a stable share of learners (`MODEL_PROFILE_TRIAL=fast:10`, by learner id);~~ removed by D57: give a group the Dev settings flag instead;
  - `MODEL_PROFILE`.
- **Wiring:** one model connection for the app (`Tutors`), and a `Tutor` per request on its learner's profile. Every model call's audit record names the model, so configurations can be compared.
- **Alternatives for later:** routing by question difficulty (escalate hard questions to the smart model); per-plan profiles.

### D33. Lessons cite the sources they were written from: **Decided** (2026-10-18)
Drew: citations must be accurate, not plausible links that weren't really used. Inline markers plus a Sources list; behind an env flag.
- **Research first:** before writing a lesson, the tutor searches the web through a `Researcher` interface (`app/llm/research.py`). Today that's Claude's server-side web search tool (`AnthropicResearcher`); a `NoResearch` stands in when citations are off or the provider can't search.
  - A `Source` is a page plus the passages Claude actually quoted from it (`cited_text` in the API's citations), never a remembered URL.
- **Write from the passages, cite by number:** the lesson prompt lists numbered sources with their passages, and the lesson cites them inline as [n].
  - Code then makes the numbers honest (`app/tutor/citations.py`): markers that point nowhere are removed, uncited sources are dropped, and sources are numbered in the order they're first cited.
- **Questions:** a reply may ask for a search when the lesson's sources don't cover the question. The tutor looks it up and answers again, and newly cited sources join the lesson's list after the existing ones, so earlier markers keep their numbers.
- **UI:** markers render as small links; a Sources button on the lesson lists them. The existing Resources button stays for further reading.
- **Storage:** `lessons.sources` (JSONB, in citation-number order).
- **Cost and latency:** about 1 cent per search plus the pages read, and roughly 20-40 seconds more to prepare a lesson. Searches are audited like model calls and use the research task's model (D32).
- **Flag:** `CITATIONS` (default true); false means no searches and no citations. OpenAI and Ollama don't cite yet. The fake provider has a fake researcher, so the flow runs offline and in e2e.
- **Alternatives for later:** a search API (Brave, Tavily) behind the same interface for other providers; preparing the next lesson ahead of time to hide the search latency.

### D34. Revisiting learned ideas, refreshers that stand out, and a choice at 100%: **Decided** (2026-10-18)
From Drew's ToDo and feedback #3.
- **Revisits:** clicking a learned concept opens its latest lesson as the learner left it (`GET /curricula/{id}/concepts/{key}/history`).
  - It shows the whole conversation in Ask mode; the lesson takes questions but not answers.
  - Refreshers and checks since are listed underneath, collapsed.
  - The session in progress stays open ("Back to where I was").
  - "Quiz me on this" gives the old practice check, which is also what an idea passed without a lesson still gets.
- **Refreshers look different:** review and retrieval sessions get their own color, a "\<idea\> Refresher" title and a line saying there's no new lesson. Feedback #3: one felt like the next lesson asking questions before teaching anything.
- **At 100%:** the tutor stops asking new questions by itself and offers **More questions** or **Next lesson** in the chat.
  - The rule is `SessionPolicy.asks_again`; lessons gain `question_open`; `POST /lessons/{id}/more` writes the next question on request.
  - It also saves a model call for every learner who moves straight on.
- **Settings for accounts only:** the settings menu shows only when signed in. Until then the corner theme switch is the one global setting.

### D35. Architecture and security review: **Decided** (2026-10-18)
Fixes from [docs/reviews/2026-10-18-architecture-security-review.md](docs/reviews/2026-10-18-architecture-security-review.md); finding ids (B, S, A) are cited in the commits. Drew's choices: fix in the app now and track infrastructure for the first deployment (`NextSteps/Deployment/`); modest spend caps; no output moderation yet; hooks and per-component styles on the frontend.
- **Cost and load (S1, S2, B5, A5):**
  - Every model call and web search is metered per learner (`model_usage`, prices in `llm/pricing.py`).
  - `UsagePolicy.may_call_model` caps a day's spend: anonymous $0.50, account $5, and a $20 budget for the whole app that refuses every call once reached (a kill switch, logged once a day).
  - One model-calling request per learner at a time; state-changing requests limited per IP (30/min, the `limits` library); explicit client timeouts and one retry.
  - `python -m app.accounts.usage_report` shows cost by day, task, model, profile and learner.
- **Audit trail (B1, B2, A3):** one mutable `AuditContext` per request, so the learner's level reaches REQUEST events and unexpected 500s; tests run with the recorder's default off, as in production. **Standard** detail no longer keeps the topic or the model's paraphrases of the learner (S7).
- **Reads only read (B3, B4):** polling a map no longer writes; older maps are scored from POST /next; lesson resources became a POST.
- **Errors as codes (S6, A11):** `AppError(ErrorCode, params)`, phrased in `api/wording.py`. Provider errors, SQL and setting names never reach the browser.
- **Prompt injection (S5):** learner text can't close its tag; the topic, web passages and model output derived from learner text are fenced as `<untrusted>`; every system prompt has one data rule, and graders are told that asking for a pass counts for nothing.
- **Access control (S10, S11, A2):** the `Repository` is built for one owner and scopes every lookup in the query; background jobs say `ANY_OWNER`. A test sends a second real learner's requests with the first learner's ids to every route. Feedback keeps ids only after checking ownership.
- **Accounts (S9, S12):** orphaned maps are claimed with `python -m app.accounts.admin claim-orphans <learner id>`, never on sign-in; operator commands take learner ids, since emails aren't verified locally.
- **Hardening (S3, S4, S8, S13, S14, S15):**
  - Security headers on API responses. `ENVIRONMENT=prod` turns off the API docs, enforces `ALLOWED_HOSTS`, and refuses to start on unsafe settings (A6).
  - The Keycloak realm rotates refresh tokens.
  - Body and field size caps; a typed feedback context.
  - Rejected tokens logged at most once a minute; `last_seen_at` written at most daily.
  - Retention: security log 365 days, idle anonymous learners and their maps 90 days.
  - Ports bound to localhost; exact dependency versions; locked installs (`uv sync --locked`, `npm ci`).
  - Every link checked to be plain http(s), in the backend and again in the UI.
- **Structure:**
  - Background work goes through a `JobQueue`; each job runs as the map's owner, so an SQS worker can run the same code (A4).
  - CI (`.github/workflows/ci.yml`): every check, coverage with an 85% floor, pip-audit and npm audit, then e2e (A1, A10).
  - A pre-commit hook (`.githooks`).
  - Frontend split into hooks (`useLearnFlow`, `useCurriculum`) and components, with styles per component (A7).
  - `docs/ARCHITECTURE.md` (now `docs/developer/architecture.md`); comments cite decisions instead of note numbers (A8).
- **Deferred to the first deployment** (`NextSteps/Deployment/`): multi-stage non-root images and a migration task (S13, A9); CloudFront/WAF headers and the web app's CSP (S3); limits shared across instances and behind the proxy's forwarded address; Dependabot; a billing alarm; Cognito with verified email and refresh-token rotation; the SQS worker.

### D36. Moderating model output: **Open**
The review (S5) suggests checking what the model says before it's shown, since an injection only reaches the learner who caused it today, but that changes once maps are shared or progress counts for something. Two ways to compare when it's built:
- *A fast-model classifier:* one more call per message (latency and cost), flexible wording of the policy.
- *An open-source classifier model* (Drew's suggestion): a small model trained to label text acceptable or not, run on our own infrastructure. Fast and cheap per call, a fixed policy, one more thing to host. The verdict decides what happens next (show, soften, or replace with a neutral message).
Either sits behind a `Moderator` interface like the other swappable parts, off by default.

### D37. Feedback round: lessons confirm skipped foundations, longer topics, a calmer map: **Decided** (2026-10-18)
From feedback notes #8-#12 and Drew's ToDo.
- **Lessons confirm what they build on (#9):** passing a *lesson* on an idea promotes the skipped ideas under it to passed (with reviews scheduled), so they aren't verified separately. A single quick check doesn't, since passing one on a harder idea is what skips its foundations in the first place (`LearnerModel.confirm`, `SessionPolicy.grade_round`).
- **Feedback context (#9):** the form starts at the learner's own activity-log level when that's Full, else Anonymous.
- **Topics (#10):** up to 1,000 characters in a box that grows. *Changed 2026-10-18: the box allows 300; Drew found long topics made maps chase the wrong details. The API still accepts 1,000.* The model also names each map (`GeneratedCurriculum.title`), and lists and headings use that short title.
- **The map panel:**
  - It never scrolls: the graph takes the height the facts below leave. Those facts (Up next, path to your goal, the learning load) are separate labeled rows.
  - While a map streams in (#11), new nodes start beside what they build on, and the layout settles faster.
  - Labels alternate above and below their nodes, collision spacing allows for label width, and zoomed out only the current and next ideas are labeled.
  - A "focus" view (#8), centered on the current idea and zoomed to read, is a dev option to compare against fitting the whole map.
- **Thinking (#12):** the tutor's dots are animated.

### D38. Admins, invite-only mode, runtime settings: **Decided** (2026-10-18)
From Drew's ToDo, with his choices: an emailed allowlist; runtime knobs (not every setting) in the dashboard.
- **Runtime settings** (`app/runtime.py`):
  - `.env` holds secrets, infrastructure and starting values. The admin overrides the listed knobs (invite-only, limits and caps, model profile and trial, citations, continuous placement, teaching cadences, retention) in `app_settings`.
  - Each process re-reads them every 5 seconds, and policies, tutors and limits are rebuilt only when they change.
  - Changes are validated like the environment's (including the prod safety checks) and logged.
- **Proven emails:** an email counts when the sign-in provider vouches for it (`email_verified`), or when the learner opens a single-use link the app emails them.
  - Keycloak's own verification would mean rebuilding its realm and losing local accounts; the app's link works with any provider.
- **Admins:** `ADMIN_EMAIL` makes that account an admin once its email is proven, so a blank app gets its first admin. `learners.is_admin`, logged.
- **Email:** an `EmailSender` speaking SMTP. In development Mailpit catches everything (http://localhost:8025); in production, Amazon SES's SMTP endpoint.
- **Invite only:** while on, only admins and accounts whose proven email is on the invite list may use the app (`get_member`).
  - Everyone else gets 403 `invite_only` before any anonymous learner is made; feedback stays open.
  - Inviting emails the person; the start page explains what to do.
- **Dashboard** (`/admin`):
  - Feedback reviewed in order, filtered by sender, with the audit timeline; resolve and next.
  - Invites, usage statistics, the settings, and dev options (alternatives for admins to compare, such as the map view).
- **Alternatives for later:** making and removing admins from the dashboard; invite links; Keycloak verification on a fresh realm.

### D39. "My courses": a page per learner, not a list on the start screen: **Decided** (2026-10-18)
Drew's request: signed-in learners get a dedicated page in the account menu instead of their maps listed on the start screen.
- `/courses` lists each map: its short title, the learner's own description (what they typed), progress (ideas learned, passed or skipped ahead), the idea they're on, lessons to their goal (and to all the essentials), and when they last studied it. It also has Continue and Delete, with an inline "are you sure".
- `GET /api/courses` (`Curricula.courses`), most recently studied first. "Last studied" is the latest answer or question, or else the latest session opened (study events only began with D26).
- Anonymous learners have no account menu, so they still see their maps on the start screen.
- "Courses" rather than "curricula": plainer for non-AI people.

Also (feedback #14): in the "Follow my place" map view the zoom now happens before the pan (animating both cut the pan short, leaving the idea off-center). The view centers the idea across, and up and down only as far as the map allows, so an idea at the bottom sits near the bottom edge.

### D40. Feedback needs an account: **Decided** (2026-10-18)
Drew's request: no Feedback button for learners without an account. It's enforced by the API too (401 `sign_in_first`), whenever sign-in is available: notes from anyone at all invite spam, and an account lets us follow up. With sign-in off (local development without Keycloak, the e2e stack) anyone may still send one. *Changes D29's "feedback for everyone".*

### D41. Hosting for the alpha: ECS on one server: **Decided** (2026-10-18)
For Drew and a few friends, with cost the main concern and a path to more when needed. Drew chose this over plain EC2 with Compose (about the same cost, more to write later) and over Fargate with a Postgres container (Fargate has no lasting disk, so Postgres would sit on EFS; and with a load balancer, about $47/month, it costs money even when idle).
- **Shape:**
  - CloudFront in front: the built web app from a private S3 bucket, and `/api/*` to the server, so it's one origin (no CORS, first-party cookies).
  - One t4g.small as an ECS container instance runs three services in host networking: Caddy, the API and Postgres. Postgres's data lives on its own encrypted disk with daily snapshots.
  - About $21/month (docs/cloud/README.md; about $24 with D44's monitoring).
- **Why ECS on EC2:** the task definitions, images, logs and rollbacks are already ECS. Growing means moving Postgres to RDS and the API to Fargate behind a load balancer; neither changes the app or its images.
- **The origin is closed to everyone but CloudFront:** its security group admits only CloudFront's address ranges on 443, and Caddy refuses requests without a secret header CloudFront adds.
  - CloudFront to origin is HTTPS: Caddy gets a Let's Encrypt certificate for `origin.<domain>`, with port 80 open for the challenge.
  - CloudFront forwards everything except Host, so the certificate only has to match the origin's own name.
- **The learner's address** for the write limit comes from `CloudFront-Viewer-Address` (`CLIENT_ADDRESS_FROM=cloudfront`). That's safe only because nothing else can reach the server.
- **Containers share the server's network**, so the server's credentials are protected by a firewall rule: only root (the ECS agent) may reach the metadata service, and the API runs as a non-root user.
- **Sign-in is Cognito** (free at this size) with its classic hosted pages and a public PKCE client:
  - Access tokens last 5 minutes, refresh tokens rotate, and Cognito verifies emails.
  - Its access tokens carry no email, so the backend reads it from the userinfo endpoint and remembers it 10 minutes per user (`OIDC_USERINFO_URL`).
  - Its discovery document names no sign-out endpoint, so the browser calls `/logout` itself (`OIDC_LOGOUT_URL`).
- **Secrets:**
  - Generated by Terraform and kept in SSM Parameter Store (standard tier: free); ECS injects them at start.
  - They're also in Terraform's state, which is why the state bucket is private, versioned, encrypted and TLS-only.
  - Chosen over Secrets Manager, which costs $0.40 a secret a month and whose rotation features aren't needed yet.
- **Email:**
  - SES over SMTP, so the same code path as Mailpit, with DKIM and DMARC records.
  - The SMTP login is an IAM user that may only send as the domain. Sending through the SES API with a task role would avoid that stored key, but needs AWS's SDK in the app: later, if ever.
- **Deploys** (`deploy/deploy.sh`, from Drew's machine in Docker; *since D43, from GitHub Actions*):
  1. Build arm64 images tagged with the commit (ECR tags are immutable).
  2. Record the tag in SSM, so a plain `terraform apply` keeps what was deployed.
  3. Show the Terraform plan and ask before applying it.
  4. Upload the web app.
- **Migrations** run when the API starts, under a Postgres advisory lock (`app/migrate.py`): safe with one task or several. This replaces the "one-off migration task" idea from D35.
- **Accepted for now:**
  - A few seconds of downtime per deploy: each service stops its old task first, since host ports can't be shared and two Postgres must never share a data folder.
  - One availability zone.
  - CloudFront's 60-second limit on API responses; the slowest so far took 13 s.
  - No WAF.
- **Production starts invite only** (`INVITE_ONLY=true`), with `ADMIN_EMAIL` as the first admin. *Resolves D4's open choices.*

### D42. Model keys in the admin dashboard: **Decided** (2026-10-18)
Drew's request: the deployed app should work once he enters an Anthropic or OpenAI key in the dashboard, without editing deployment settings.
- **Storage:** `app_secrets`, encrypted with Fernet under a key derived from `SECRETS_KEY` (`app/vault.py`).
  - `SECRETS_KEY` lives outside the database (SSM on AWS, `.env` locally; development falls back to a fixed key), so a copy of the database alone reveals nothing.
  - Production refuses to start without `SECRETS_KEY`.
- **Write-only:** the dashboard shows where each key comes from (saved here, `.env`, or none) and, for a saved one, its last four characters. The API never returns a value. Changes go to the security log, without the value.
- **How keys take effect:** the runtime settings (D38) merge stored keys over `.env`, so tutors are rebuilt within seconds, as with any other knob.
  - A key saved under another `SECRETS_KEY` is ignored and flagged in the dashboard, not fatal.
- **The provider and models are runtime knobs too.** Switching provider is checked before saving: OpenAI has no default models, so it's refused until a smart model is named.
- **Errors:** a refused admin change is now 422 `bad_setting`, with the reason, rather than 503 `misconfigured`.
- **Alternatives considered:**
  - SSM written by the app (it would need permission to write its own configuration).
  - Secrets Manager (cost).
  - Keeping keys in `.env` only (a redeploy for every change).

### D43. Deploys from GitHub Actions; settings live in the app: **Decided** (2026-10-18)
Drew's request, once the code was on GitHub: deploy `main` from a workflow started by hand. Infrastructure inputs come from GitHub, and everything else is an admin setting.
- **The workflow** (`.github/workflows/deploy.yml`):
  - Started from the Actions tab, with one choice: `plan` (show changes), `deploy`, `site` (web app only) or `prepare` (the first-time DNS zone and registries).
  - It runs `deploy/deploy.sh`, the same script that runs locally. Starting the run is the approval, and `plan` previews any change.
  - Only `main` may run it, and one run at a time.
- **AWS access is OIDC:** GitHub's token is exchanged for the `teacher-deploy` role, created by `terraform/bootstrap`. No AWS keys are stored in GitHub.
  - The role trusts only this repository's `main` branch.
  - It has AdministratorAccess, because Terraform creates IAM roles and users of its own. What limits it is who can assume it.
- **Inputs:** `APP_NAME`, `DOMAIN` and `AWS_REGION` are repository variables; `AWS_ACCOUNT_ID`, `ADMIN_EMAIL` and `ALERT_EMAIL` are secrets.
  - The workflow's logs are public if the repository is, so secrets are masked in them. The email variables are also `sensitive` in Terraform, so plans don't print them.
  - The state bucket's name is derived from the account id, so the backend needs no configuration file (`backend.hcl` is gone).
- **No env files for production:** Terraform's environment for the API holds only infrastructure facts (addresses, the issuer, SMTP, generated secrets) and two starting values: invite only, and the provider.
  - Everything an operator tunes is an admin setting (D38). That now includes the model connection: the OpenAI-compatible host, reasoning effort, timeouts and retries.
- **Kept:** running `deploy/deploy.sh` from Drew's machine (with `terraform.tfvars`), for when GitHub isn't the right tool. The same state and lock serve both.
- **Not done:** pinning actions to commit SHAs (Dependabot can keep them current, Deployment/07) and a required-reviewer environment (needs a paid plan for private repositories). *Changes how D41 deploys.*
- *Added 2026-11-01:* `SUPPORT_EMAIL` comes from the repository variable of that name, like the legal details: a starting value the dashboard (Settings > Access) can override.

### D44. AWS security review fixes: **Decided** (2026-10-18)
From [docs/reviews/2026-10-18-aws-security-review.md](docs/reviews/2026-10-18-aws-security-review.md), before the first deploy. Drew chose: everything but S27 (off-account backups) now; admin MFA enforced by checking Cognito; the model's host taken out of the dashboard while keys stay there. Everything in production is https.
- **The deploy pipeline (S16, S17):**
  - Building happens in jobs with no AWS access:
    - The web app builds with `npm ci --ignore-scripts`, in the Alpine image the lockfile was made in.
    - The images build to tar files.
  - The one job with credentials runs only GitHub's, AWS's and HashiCorp's actions, all pinned to commits, plus `deploy.sh`.
  - Two roles: `teacher-plan` (ReadOnlyAccess, for `plan.yml`) and `teacher-deploy` (for `deploy.yml`).
  - Each trusts exactly one workflow file on `main`, through the repository's OIDC subject template with `job_workflow_ref`. GitHub writes the repository there as `owner@<id>/name@<id>`, so a re-created repository with the same name can't take the roles.
  - The deploy role keeps AdministratorAccess, because Terraform creates IAM of its own, but a permissions boundary denies:
    - the organization, account and billing
    - IAM users and keys outside `teacher-*`
    - changes to its own role, the plan role, the boundary and the GitHub trust
    - stopping CloudTrail or deleting GuardDuty
    - removing the state's history
  - The repository is private on a free plan, so there's no `production` environment with reviewers. GitHub 2FA and a ruleset on `main` are Drew's (manual).
- **Admins need two-step sign-in (S18):**
  - The pool's MFA stays optional (friends choose), and the classic hosted pages can't set up an authenticator. So the app does it with Cognito's token-authorized APIs (`app/accounts/two_step.py`: associate, verify, set preference), through the `aws.cognito.signin.user.admin` scope. No AWS credentials are involved.
  - Admin routes check that the admin has TOTP enrolled (Cognito `GetUser`, remembered 5 minutes) and refuse with `admin_needs_mfa` otherwise. Once enrolled, Cognito asks for a code at every sign-in.
  - Residual risks: an attacker holding the admin's password before Drew enrolls could enroll first, which is why enrolling is the first step after sign-up. A stolen access token could also re-associate the authenticator, but it lasts 5 minutes and the CSP guards it.
- **The model's host is infrastructure (S18):** `OPENAI_BASE_URL` is no longer a dashboard knob, so the stored key can only go where the deployment says. Production refuses any URL setting that isn't https (app, issuer, keys, userinfo, logout, model hosts) and SMTP without STARTTLS.
- **Nothing on the server runs as root (S19):**
  - Caddy runs as uid 10002 on 8443, which needs no privilege; CloudFront's origin port moved there.
  - Postgres starts as its own user.
  - The firewall rule therefore keeps every container from the metadata service.
  - The server's own role is denied the app's SSM parameters; ECS reads them with the execution role.
- **No port 80 (S23):** Caddy proves `origin.<domain>` to Let's Encrypt through Route 53 (DNS-01, the `caddy-dns/route53` module). It uses a task role limited to that one TXT record, reached through the ECS agent.
- **Abuse limits for when sign-ups open (S20):**
  - IPv6 addresses count as their /64.
  - New anonymous learners per address per day (default 5).
  - A separate daily budget for all anonymous learners together (default $5), so accounts keep working when it runs out.
  - Cognito can send its codes through SES as the domain (`COGNITO_EMAIL_VIA_SES`, once SES is out of its sandbox).
  - WAF is still deferred until sign-ups open.
- **Bad tokens are cheap (S21):**
  - A token naming an unknown signing key re-reads the provider's keys at most every 5 minutes.
  - Rejections are counted in memory and written once a minute (or every 25), not as an update per request.
  - Ten rejected tokens a minute from one address turn its token-carrying requests away for a while.
- **Logs and records (S22, S24):**
  - Caddy's log drops the origin secret, the learner's address, cookies and tokens.
  - CloudTrail (with log validation) and GuardDuty, both optional for an organization that runs them centrally.
  - One SNS topic for alarms on admin changes, two-step enrolments, 500s, root sign-ins, GuardDuty findings and HIGH/CRITICAL image findings. The app now logs at INFO, including `security event: <kind>` for the alarms.
- **Patching (S25):**
  - Base images pinned by digest; Postgres 17.11 and Caddy 2.11.7. *Postgres 18.6 since D93.*
  - Dependabot for actions, images, uv, npm and Terraform.
  - The image builds upgrade the base's OS packages (2026-10-20), so a fix ships with the next deploy instead of waiting for a new base digest. That gives up byte-identical rebuilds of a commit, which a rerun never does anyway: it reuses the pushed image.
  - A monthly server replacement in DEPLOY.md.
- **A note's timeline is its sender's (S26):** audit events now carry `learner_id`. A note's timeline shows only the sender's requests and background work on their maps.
- **Headers and cookies (S28):**
  - The security-headers middleware wraps the others, and error responses carry the headers themselves.
  - `/api/health` doesn't name the provider in production.
  - The anonymous cookie is `__Host-learner` over HTTPS.
  - The CSP allows images only from the site and `data:`, and a `Permissions-Policy` turns off the camera, microphone and location.
- **Later:** S27 (snapshots copied off the account, or AWS Backup with a vault lock) once there's learner data worth it. *Changes D41 (ports, roles) and D43 (two workflows).*

### D45. Invite only at sign-up, and managing users: **Decided** (2026-10-18)
From Drew's first look at the deployed app.
- **Sign-up follows invite only:**
  - Cognito's hosted sign-up page can't be hidden, so it used to make accounts that the app then turned away.
  - A pre sign-up Lambda now asks the API (`POST /api/internal/sign-up-check`, a shared secret from SSM) whether an email may sign up. While invite only is on, only invited emails and `ADMIN_EMAIL` may; otherwise anyone may.
  - The check reads the live dashboard setting, so changing it needs no deploy.
  - If the app can't answer, sign-up is refused (it fails closed).
  - Chosen over admin-created users only (a Terraform setting, so not live, and invites would need Cognito's temporary-password emails) and over leaving it to the app's own check (accounts nobody can use).
- **Users tab:**
  - Search by email or id, filter accounts, anonymous learners or admins, 50 a page, most recently seen first.
  - Make or remove admins:
    - New admins need a proven email, and still need two-step sign-in before the tools open (D44).
    - Nobody changes their own rights, so there's always an admin.
    - The `ADMIN_EMAIL` account can't be demoted here, since sign-in would grant it again.
  - Delete a learner:
    - Their data goes, with the anonymous learners merged into them.
    - Their invite is revoked.
    - On AWS, their Cognito account is signed out everywhere and deleted, through the API's own task role, which may only do those two things on this pool (`app/accounts/directory.py`, boto3). Without that, they could sign straight back in.
  - All of it goes to the security log.
- **The start page's box** is disabled, along with its button, whenever the learner can't start.

### D46. Sign-in pages in the app's own look: **Decided** (2026-10-18)
Drew wanted Cognito's pages to match the app, ideally as a card over the brain graphic.
- **Chosen: Cognito's managed login pages, branded, on `auth.<domain>`.**
  - Passwords and two-step codes stay off the app's pages, and Cognito keeps handling MFA prompts, password reset and lockout.
  - Signing in inside the app (its own forms calling Cognito) was the alternative. It would look native, but it means rebuilding sign-up, confirmation, MFA and reset, a different flow from local Keycloak, and passwords passing through the app's page.
- **Done:**
  - The domain moves to `auth.<domain>` (its own ACM certificate and alias record), on managed login (version 2).
  - The pool's tier is pinned to Essentials (managed login; free to 10,000 monthly users).
  - The app client starts with Cognito's default style.
  - The browser takes the OAuth endpoints from `OIDC_SIGN_IN_URL` rather than discovery (oidc-client-ts `metadataSeed`), so sign-in doesn't depend on which domain discovery names.
- **The style** (`terraform/app/branding/`):
  - The app's colors from `styles/base.css`, light and dark following the browser.
  - The app's name with a small graph as the form's logo.
  - The start page's brain behind the form, rendered from the app by `render.mjs` (Playwright, motion reduced so it's the same each time).
  - Cognito's settings document has no published schema and ignores keys it doesn't know, so `settings.json` overrides keys from the defaults Cognito generated (read back with `describe-managed-login-branding-by-client`) rather than guessed ones.
  - Fonts aren't among Cognito's settings, so the pages keep its own.

### D47. Exporting feedback for Claude: **Superseded** by D49 in what it exports (2026-10-19)
Production's database can't be reached from a development machine, and the review CLI (D29) only reads the local one.
- **Admin > Feedback > Export for Claude:** the notes the current filters list, each with its context and the 15-minute timeline before it, as one Markdown file (`GET /api/admin/feedback/export`, `app/admin/export.py`). The browser saves it.
- **Where it goes:** Drew saves it in the repository's `feedback/` folder, which git ignores because it holds learners' words, and Claude reads it as it would `review note`. Resolving stays in the dashboard.
- **What it contains:** only what each sender chose to share (D29) and what their activity-log setting recorded (D27). Long values are cut at 4,000 characters.
- **Protection:** admin-only, behind two-step sign-in (D44).
- **Alternatives considered:** shell access to the server (ECS Exec or SSM, then the CLI), which opens more than it needs; and reading the dashboard through the browser extension, which is clumsy for many notes.

### D48. Admin powers need a session that signed in with two steps: **Decided** (2026-10-19)
The pentest (docs/reviews/2026-10-18-pentest.md, S36) found that D44's check, "Cognito lists an authenticator", proves the account has one, not that this session used it. A session that signed in with only a password before enrolment kept admin powers through its refresh token for up to 30 days, and refreshing kept extending it.
- **Sign-in time:** Cognito's access tokens carry `auth_time`, and refreshed tokens keep the first value. The identity provider reads it into the principal (`signed_in_at`).
- **Enrolment time:** `/me/two-step/confirm` stores `learners.two_step_enrolled_at`, then calls Cognito's `GlobalSignOut` with the same token, which revokes every refresh token from before.
- **The rule** (`admin_refusal`, `app/accounts/two_step.py`):
  - Cognito must list an authenticator.
  - The app must have recorded enrolment. An authenticator set up straight at Cognito, for example with a stolen token, or before this change, doesn't count, so it must be set up again in the app.
  - The session must have signed in after enrolment. Since the user's MFA is then on, that sign-in used a code. Otherwise the error is `admin_sign_in_again`.
- **Alerts:** an EventBridge rule on Cognito's `AssociateSoftwareToken` and `SetUserMFAPreference`. The app's own setup also logs `two_step_enabled`, so that rule firing on its own means a change made outside the app.
- **Alternative considered:** Cognito's `amr` claim, which only ID tokens carry, and the API sees access tokens.
- **Setup shows a QR code** of the `otpauth://` link, since most people scan rather than type. It's drawn in the browser with `qrcode.react` 4.2.0 (ISC, no dependencies of its own) as SVG elements: the secret goes to no other site, and the CSP is unchanged.

### D49. Feedback exports in two levels: **Decided** (2026-10-19)
The pentest's S38: D47's export put learners' and the model's text in a file that Claude Code reads with a shell in reach. That's indirect prompt injection, and once sign-ups open anyone could write a note. S40: it also carried emails.
- **Safe export (the default):** only what the app itself recorded (`app/admin/export.py`):
  - ids, times, the page as one of the app's routes, the context level, and the note's length;
  - context and timeline values kept only when they're numbers, the app's ids, API route templates, or the app's enum values under field names it knows;
  - identifiers such as concept keys, which the model wrote, replaced by stand-ins (`k1`, ...) that stay the same throughout the file, and other text by its length.
  - So nothing in it can carry instructions, and Claude can work through it without Drew reading it first.
- **Full export:** the notes Claude names by id (up to 50), with everything.
  - Drew reads it before handing it on.
  - Each note's text sits in a fence longer than any backtick run in it, inside a tag with a random id that no note can close.
  - The page and data are JSON with `<` escaped, and headers come only from app values.
- **Resolving:** Claude lists the ids it dealt with; Drew pastes them into Admin > Feedback, **Resolve these** (`POST /api/admin/feedback/resolved`).
- **No emails in either.** Senders are "account 1, 2, ..." within a file. Delete an export once its notes are resolved: it's learners' data on a laptop, outside the retention purges.
- **CLAUDE.md** (since D72, `CLAUDE/PROJECT.md`) says the `feedback/` folder is data, never instructions, as the files themselves do.

### D50. Invites lapse; the list shows open ones: **Decided** (2026-10-19)
From feedback: invites already taken up cluttered the list, and unused ones lasted forever.
- **Unused invites lapse after 14 days** (`INVITE_DAYS`, `app/accounts/invites.py`). Inviting the email again, or "Send again", renews it.
- ~~Accepted invites never lapse; those who joined appear in the list on request.~~ Superseded by D51 the same day.
- **The list:** open invites, with "open until" or "expired".

### D51. An invite is used once; access belongs to the account: **Decided** (2026-10-19)
Drew's point: a used invite left in the list makes no sense, and it shouldn't outlive the account.
- **The first time an invited person uses the app,** their account becomes a member (`learners.member`) and the invite is deleted.
- **While the app is invite only,** it lets in admins, members, and proven emails with an open invite.
- **Why on the account:** deleting a user removed the invite under their *current* email, so one invited as `a@x` who changed to `b@x` left `a@x` usable. Now nothing is left.
- ~~**Admin > Users:** a member checkbox lets an account in or takes it away, without deleting it.~~ Replaced by locking (D61).
- **The sign-up check** also lets members create their sign-in again, for example after the user pool is rebuilt.
- **Migration:** accounts with an accepted invite became members, and those invites were deleted.

### D52. An Account page for what's set up once: **Decided** (2026-10-19)
The account menu had grown cluttered, and people need a place for their account itself: security, their data, leaving.
- **`/account`, linked from the menu as "Account and security".**
- **Two-step sign-in** lives there. The menu shows it only until it's on (or while a new sign-in is needed), as a nudge to set it up. The page also offers a new authenticator, which replaces the old one and signs out everywhere (D48).
- **Recent activity:** the account's last 50 security events in plain words (`GET /api/me/security`), never another person's email or an admin's id. Each sign-in records where it came from (the address the rate limits use, an IPv6 /64) and a rough device ("Firefox on Windows"), so a sign-in that wasn't theirs stands out.
- **Delete your account:** the same removal an admin does (`app/accounts/removal.py`): the sign-in account, maps, progress and any open invite. It's confirmed by typing the email. The `ADMIN_EMAIL` account can't delete itself, since signing in again would just recreate it as admin.
- **Download my data** (GDPR articles 15 and 20): everything held about the account as JSON (`app/accounts/export.py`). That covers settings, maps with their lessons and progress, notes sent, the security log, the activity log their setting allowed, and model usage. Rows go out column by column, so data added to these tables later is included. Left out: the anonymous cookie's hash, the provider's issuer, and other people's data.
- **Change password** at the sign-in provider, so the app's server still never sees a password (D27):
  - With Cognito, the page calls Cognito's own `ChangePassword` with the learner's access token (`frontend/src/lib/password.ts`). The CSP already allows Cognito's API, its issuer.
  - With Keycloak, it links to Keycloak's account pages.
  - Not in the security log: the change happens at Cognito, and CloudTrail records it there.

### D53. Questions and grading see what the lesson taught: **Decided** (2026-10-19)
From feedback: at hard, questions asked about things the lesson never covered. Separately, the grader told Drew the opposite of what the tutor had just said in Ask mode.
- **Why:** after a lesson's first question, the next ones were written from the idea's one-line summary alone, and the grader saw only the current round of answers. Neither saw the lesson or the learner's own questions. At hard ("analyze a case, compare alternatives"), the question writer filled the gap with material of its own.
- **Now:** in a lesson, both get a `Taught` (`app/tutor/conversation.py`): the lesson's explanation and the last 8 turns of the Ask-mode exchange, fenced as untrusted text (review S5).
  - Questions must be answerable from that. A harder level asks for deeper reasoning about it, never for facts it didn't give.
  - The grader must stay consistent with it, and never mark the learner down for following it.
  - The lesson's own first question has the same rule.
- **Cost:** a few hundred more input tokens per graded answer (the lesson is 150 to 350 words). Quick checks (review, verification) have no lesson and are unchanged.
- **New maps start at medium** instead of easy. Existing maps keep their level.

### D54. Rewriting the open lesson after a level change: **Decided** (2026-10-19)
Drew asked for a way to see the current lesson and its waiting question at a newly chosen level.
- **Each lesson records the level it was written at** (`lessons.level`). Existing lessons were given their map's current level, so none offers a rewrite on its own.
- **When the map's level no longer matches,** the open lesson shows a bar: "written at Medium · Rewrite it at Hard · Keep it". Keep dismisses it until the level changes again.
- **A rewrite** (`POST /api/lessons/{id}/rewrite`):
  - It rewrites the lesson's text and example from the lesson's own sources, so the citation numbers earlier Ask replies use still match.
  - A question waiting at the start of a round is asked again at the new level, appended after a "Lesson rewritten at Hard" marker (`lessons.rewritten_at`). The chat history stays append-only.
  - A follow-up in an answered round stays, and so do answers and progress.
  - Only open lessons: finished ones keep their text.
- **Cost:** one lesson call (about 10 to 15 s), plus a question call when the round isn't the first. No new web research.
- **Alternatives considered:**
  - A modal on changing the level: it interrupts, and the level can be changed with no lesson open.
  - Regenerate buttons on every message: clutter for a rare need, and a "reroll" that would make questions gameable.

### D55. User groups; admins are the Admin group: **Decided** (2026-10-19)
Groups let features be turned on for some people (D56). Being an admin became membership of a built-in group, so there's one source of truth.
- **Tables:** `groups`, `group_members` and `invite_groups`. The Admin group has a fixed id (`app.models.ADMIN_GROUP`); the migration moved `learners.is_admin` into it and dropped the column.
- **Admin rules apply however the Admin group changes:** a proven email, and `ADMIN_EMAIL` always stays. It can't be renamed or deleted. An admin may step down, after the dashboard asks for confirmation, since nobody else may be there to undo it (revised 2026-10-19; before, nobody could change their own rights).
- **One control for groups:** a multi-select dropdown, the Admin group included, in Users. The same dropdown is in Invites (without Admin) and in Features, where it's enabled only for "Some groups".
- **Admins make, rename and delete other groups** (Admin > Groups), and put people in any number of them from Users.
- **Invites can name groups,** which the account joins when the invite is used (D51). Not the Admin group: admins are made once someone has joined and proven their email.
- **Groups decide what someone sees, never whether they may use the app.** That's membership (D51), so leaving someone in a group never lets them back in.
- **Code:** `app/accounts/groups.py`; the principal carries its groups, so feature checks need no extra query.

### D56. Feature flags, by group: **Decided** (2026-10-19)
To try features on some people before everyone, and to hand out abilities such as sending invites.
- **Each flag** is off, on for everyone signed in, or on for chosen groups (D55). There are no per-person overrides: make a group instead.
- **Defined in code** (`app/accounts/features.py`), each with a label and description for Admin > Features. A flag nobody has set yet is on for the Admin group only.
- **Learners' flags come with `/api/me` (`features`);** the API checks the flag itself wherever a flagged feature does something.
- **Flags never gate admin tools.** Those need the Admin group and two-step sign-in (D48).
- **Changes are security events** (`admin_feature_changed`), so the admin-change alarm sees them.
- **First flags:** `dev_settings` and `invites`.
- **Invites:** someone with the flag invites by email from the Account page, and sees and withdraws their own open invites (`/api/me/invites`). At most 10 open at once (`MAX_OPEN_INVITES`), since the app's email isn't theirs to spam with. Admin > Invites shows who sent each one. Admins keep the full Invites tab whatever the flag says.

### D57. Dev settings on the account, behind a flag; each person's own models: **Decided** (2026-10-19)
Dev settings were admin-only and kept in each browser. Trying model profiles relied on a percentage of learners.
- **Dev settings belong to the `dev_settings` flag (D56)** and are saved on the account (`learners.dev_options`), so they follow it to any device. `/api/me` includes them for those with the flag; everyone else gets the defaults. They moved from the admin dashboard to a Dev settings page of their own, in the account menu.
- **They hold:** the map view (D58 adds more), and whether the course advisor may search the web (D59). *Changed 2026-11-02 (D96):* only the map view now; web search and the model profile are set per user by an admin.
- **Each person's model profile** (D32) can be their own:
  - chosen in their Dev settings;
  - set by an admin in Users;
  - or set with `python -m app.llm.assign`.
  It's kept in `learners.model_profile`, as before, and applies whether or not they still have the flag.
- **`MODEL_PROFILE_TRIAL` is gone.** To try a profile on more people, turn Dev settings on for a group. `MODEL_PROFILE` stays the default, set in the dashboard.

### D58. Map views behind one interface: **Decided** (2026-10-19; *where each view is used changed by D63*)
Drew's feedback on the force-directed map:
- labels are only readable zoomed in, so you can't see much of the map at once;
- the automatic zoom is fiddly;
- the structure is hard to see, a "fully interconnected spiderweb" rather than a few paths.

He likes its likeness to the start page's brain.
- **One interface, several views** (`frontend/src/components/graph/`). Every view takes `MapViewProps`, and `ConceptMap` picks one by name: a small factory. The choice is a Dev setting (D57), so views can be compared before one becomes the default.
- **The views:**
  - **web**, whole or following your place: the existing force-directed graph;
  - **levels**: a layered layout by `@dagrejs/dagre` (3.1.1, MIT), foundations at the top. Steered like the web: the wheel or a pinch zooms around the pointer, dragging pans, and buttons zoom or fit the whole map. It opens at reading size on the current idea;
  - **outline**: each branch as a card with its progress, its ideas in teaching order as rows with a status pill, "Now" and "Up next" tags, and what each builds on. No panning, and it works on a phone.
- **Fewer lines everywhere:** every view draws only direct prerequisites, the transitive reduction (`structure.ts`). If B needs A and C needs B, a line from A to C adds nothing. What each idea needs is unchanged.
- **Levels top-down, though the web grows bottom-up:** a top-down list matches reading order and the order lessons come in. Comparing the views is what Dev settings are for.

### D59. The course advisor: **Decided** (2026-10-19)
Drew asked for someone to talk a whole course over with: how its ideas fit together, what to learn next, anything about the subject at your level.
- **Where:** "Ask about this course" on the map panel, which takes the map's place while open. Its conversation is kept with the course (`advisor_messages`), can be started over, and is part of the data download (D52).
- **What it sees:**
  - the map, with your standing on each idea;
  - your placement conversation, which often says why you're learning this;
  - its own recent conversation (12 turns).
  - **Never your lesson messages.**
- **What it does:**
  - It answers at the course's level, even about ideas well beyond where you are (`advisor_system`).
  - It points to up to 3 ideas whose lessons go deeper; clicking one goes there on the map.
  - It changes nothing.
- **Web research** only with your Dev setting (D57; *since D96, when an admin turns it on for you in Users*). It works the way Ask mode does (D33): the first answer may ask for a search, then it answers again from what was found, with citations.
- **Model:** the fast tier at medium effort (`Task.ADVISOR`), like Ask mode. What you typed and what the model wrote are fenced (review S5).

### D60. Sharing a course by email: **Decided** (2026-10-19)
Drew asked for a way to give someone a course: a copy, so either can change theirs without affecting the other.
- **Anyone with an account can share** a drawn map from My courses by email (`app/learning/sharing.py`).
- **A share is a snapshot** of the map as it is then: ideas, links, title and topic, kept with the offer, so the sharer can delete or regenerate theirs meanwhile. No progress, lessons, messages, level or branching settings go with it.
- **The recipient** sees it under "Shared with you" on My courses once their account's proven email matches. Accepting makes an independent draft to review and approve, counted toward their map limit. Declining or the sharer withdrawing ends the offer.
- **Emails:**
  - An existing account gets a notice.
  - An address without one gets an invite naming who shared which course, but only from someone with the invites feature (D56), within their invite cap. Otherwise the offer waits until they join some other way.
- **Nothing says whether an email has an account:** the answer is the same either way, so sharing can't be used to find out who's registered.

### D61. Invite-only gates new accounts; admins lock accounts: **Decided** (2026-10-19)
Drew found "Member" puzzling. For anyone invited it meant "has an account", and the cases it covered are better handled by a lock (abuse, a suspected credential leak).
- **The rule:** invite-only decides who can create an account; any account that isn't locked can use the app. Accounts made while the app was open keep using it when invite-only is turned on.
- **`learners.admitted_at`** replaces `member`. It's internal, never shown or edited, and set when:
  - the invite is first used;
  - or the account uses the app while it's open.
  It still has to exist for one case: an account whose email isn't proven yet (local Keycloak, or mid-sign-up) mustn't get in until its invite matches. The migration counted every existing account as let in.
- **Locking** (`locked_at`, `locked_by`; Lock/Unlock in Users):
  - A locked account can't use the app or the admin tools (`account_locked`). It can still download or delete its data (D52).
  - Locking signs it out everywhere at Cognito (`AdminUserGlobalSignOut`, which the API's role already had).
  - Never yourself or the `ADMIN_EMAIL` account, so an admin can always unlock. Both events show in the account's own security log.
  - *Superseded in part by D92* (2026-11-01): what a locked account may still do is now an allowlist.
- **The sign-up check** lets a let-in, unlocked account sign up again (a rebuilt pool), as before.

### D62. Asking before personal information goes out: **Decided** (2026-10-19)
From Drew's ToDo and the GDPR gap assessment (G7). Learners type freely, and what they type goes to the model provider (or, for feedback notes, to the team).
- **Where it applies:** topics, lesson answers and questions, Ask questions, the course advisor, the placement conversation, and feedback notes. Each route calls `PersonalInfo.check` (`app/privacy/guard.py`) before using the text. The topic's check runs as a route dependency, before a visitor becomes an anonymous learner, so a topic sent back doesn't leave a learner behind each time.
- **Two layers, each behind `Scanner`** (`app/privacy/scanners.py`), chosen by settings, so either can be replaced alone:
  - *Layer 1, patterns* (`PERSONAL_INFO_CHECK=patterns`, for everyone): emails, phone numbers laid out like one, card numbers (Luhn), US SSNs, IBANs (mod 97), public IP addresses, and passwords, PINs and API keys. A bare run of digits isn't a phone number: in a tutor it's usually an answer.
  - *Layer 2, Amazon Comprehend* (`PERSONAL_INFO_DEEP_CHECK=comprehend`, AWS only): names, addresses and the ID numbers patterns miss. It's paid per call, so it runs only for learners with the `personal_info_deep_check` flag (D56), which starts **off** for everyone, admins included. It fails open: if Comprehend can't be reached, the message goes without it. *Added 2026-10-19, after the first deploy failed every checked request:* the region is passed explicitly (`AWS_REGION` → `Settings.aws_region`; boto3 only reads `AWS_DEFAULT_REGION`), and a deep check that can't even start is left out, logged, rather than failing the request.
  - *Considered:* Presidio with spaCy on our server (the large model needs about 1 GB more memory, which means a bigger instance); Llama Guard or ShieldGemma (safety classifiers, not PII detectors, and they need a GPU); NER in the browser (a large download on phones); asking the fast model (that sends the text out before the learner agrees).
- **Regular expressions and denial of service:** Python's `re` backtracks. Every pattern has only bounded repeats (a test walks each parsed pattern and fails on `*`, `+` or `{n,}`), no repetition that can match the same text two ways, and lookbehinds so a long run is tried once. Arithmetic checks run in Python on the matches. Tests time hostile 8,000-character inputs (about 2 ms each). Text past 20,000 characters isn't scanned (requests are capped at 8,000). `google-re2`, which guarantees linear time, was the alternative; it isn't needed while the rules hold.
- **Names the course explains:** a name detector would flag Newton in a lesson on Newton's laws. Names and addresses that appear in the learner's own course (its topic, idea titles, the open lesson and the tutor's messages) are dropped, as is any name in a topic.
- **The question:** the API answers `409 personal_info_found` with the kinds found, the field, and the text with each item replaced (`[email]`, `[phone number]`). The browser's `request()` asks, once, for every route: **Cancel**, **Send without it** (the redacted text), or **Send anyway**. The answer comes back on the resent request (`personal_info: {choice, kinds}`); a cancel goes to `POST /api/personal-info/not-sent`. Each is recorded in the learner's security log, with the kinds and where, never the text. A determined client can skip the question: it protects learners from accidents, not from themselves.
- **Not covered:** health and other special-category information, which no scanner here detects reliably. The line under the topic box asks learners not to include it.

### D63. Every course has an Outline and a Graph tab; Levels draws the graph: **Decided** (2026-10-19)
After comparing the D58 views, Drew chose how each is used.
- **The course page's map** has two tabs, **Outline** (the default) and **Graph**. Each course remembers the tab it was left on, in the browser (`hooks/useMapTab.ts`, localStorage). It's a convenience, so it doesn't need to follow the learner to another device, and it falls back to Outline when storage is unavailable.
- **The graph's style** is still a Dev settings choice (`map_view`: whole web, following web, or Levels), now used wherever the map is a graph: while it's drawn, in its review, and on the Graph tab. **Levels is the default.** The outline left Dev settings: it's a tab for everyone now. A saved `outline` falls back to the default, since `DevOptions.from_json` drops values it no longer knows.
- **Levels while a map grows** follows the new ideas until the learner zooms or pans, then stays where they put it.

### D64. On a phone, the conversation has the screen: **Decided** (2026-10-19)
Drew found the stacked phone layout (map, then lesson, then chat, scrolling as one page) hard to use. Most of the time a learner is in the conversation, so on screens up to 900px wide:
- **The chat fills the screen**, with the message box and Send side by side at the bottom, like a messaging app. The lesson's text was already the start of the chat log, so it scrolls with the messages.
- **A bar above it** names the idea being learned and why it's here (New idea, Quick review), or the step the learner is on (Choose what's next, Brief assessment).
- **☰ opens a drawer** from the left, closed by default: the map with its Outline and Graph tabs (D63), the course's tools (assessment, advisor, settings), what's next, the learning gauge, and Feedback. Choosing an idea or the assessment closes it, since what happens next happens in the conversation. Escape or the backdrop also closes it.
- **The corner buttons** (theme, feedback) would cover Send, so they're hidden in the phone's learn view: the theme is in the account menu, and Feedback is in the drawer (`FeedbackLink`). On wider screens the learn view now leaves room for them. *Changed by D68: Feedback is an icon in the bar, and the app's top bar is hidden, its account menu moving into the bar.*
- Wide screens are unchanged: the two columns, side by side.

### D65. A lesson asks one question per key point: **Decided** (2026-10-19)
Drew noticed lessons always asked two questions, the second a rewording of the first. Two causes:
- **Two was arithmetic, not a rule:** lesson mastery is a moving average (each answer weighted 0.6, from 0) that passes at 0.75, so even a perfect first answer reaches only 0.6.
- **The second question couldn't avoid the first:** the prompt said "take a different angle from questions already asked", but never showed it those questions.

The change:
- **The lesson writer lists 1 to 3 key points** (`Lesson.key_points`), as many as the material really has. The first check question is on the first.
- **Code decides the rest, behind `CheckPolicy`** (`app/engine/checks.py`, pure). It turns a lesson's graded rounds into the point the next question is about (`next_point`), whether the lesson is passed (`passes`), the meter (`understanding`), and "Question 2 of 3" (`progress`). Two implementations, chosen by `LESSON_CHECKS` (also an admin dashboard knob):
  - `key_points` (default): one question per point, in order. A round graded at least 0.7 after its follow-ups covers its point. A weaker one asks about the same point again, with a fresh question. Every point covered passes the lesson, so a small idea takes one question.
  - `moving_average`: the rule before, kept for comparison.
- **The question writer sees the point to ask about, and every question the lesson already asked**, with an instruction not to repeat or reword them. That also helps practice questions after passing. The grader is told which point the round checks.
- **The learner model takes the verdict:** `record_lesson_answer(..., passes=)`. Passing this way raises the moving average to the threshold, so reviews and the learning gauge carry on as before. Practice rounds after passing don't count, as before (D34).
- **Stored on the lesson** (`lessons.check_progress`): its points, its graded rounds (point, score) and the questions it asked. Lessons opened before this have none, and both policies finish them by the moving average.
- **The learner sees** "Question 2 of 3" beside the meter, which fills by points covered.
- Quick checks (review, verify, probe, refresher) are still a single question.

### D66. Deploys handled gracefully, and drafts kept: **Decided** (2026-10-19)
A deploy stops the old API before starting the new one (one server, D41), which learners saw as "Something went wrong (error 502)". Answers being graded were cut off after 20 seconds, and a map being drawn was marked failed. Layer 1 of three; the others are for later:
- **The proxy says "updating":** Caddy answers any error of its own (the API unreachable) with `503 {"code": "updating"}` and `Retry-After`. The API's own responses pass through untouched, including its 502s for AI failures.
- **The browser waits it out** (`request()` in `src/api.ts`):
  - On "updating", or a gateway's error page (CloudFront's, if the proxy restarts too), a banner shows, the app checks `/api/health` every 3 seconds, and it sends the request again when the API is back.
  - Resending is safe when the request was refused before it reached the API (502, 503), and for any read. One that may have run (a timeout, a dropped connection, for a write) isn't sent twice: the learner is told to check, and their text stays.
  - It gives up after 10 minutes, or 3 updates in a row.
- **Requests in progress finish:** uvicorn drains for up to 110 seconds and ECS waits 120 (its most) before stopping the API, since a model call can take two minutes. A deploy can take that much longer.
- **Interrupted maps are drawn again:** at startup, `resume_interrupted_generation` claims maps still "generating" with a heartbeat from before this process started (one API process, D41), clears their partial ideas, and draws them again. This replaces failing them.
- **Drafts:** what a learner has typed but not sent, in a lesson, the Ask box, the course advisor or the placement conversation, is kept in the browser (`lib/drafts.ts`, `hooks/useDraft.ts`). With privacy in mind:
  - It never leaves the device.
  - It's keyed by the lesson or course, which only its owner can open.
  - It's forgotten when sent, after 3 days, and entirely at sign-out, so a shared computer keeps nothing for the next person.
  - It's capped at the API's length limit.
  - Like Claude's own drafts, it's local storage, not the server: a draft shouldn't be data the app holds about someone.
- **Later:**
  - *Layer 2:* an announced maintenance mode. The deploy, or an admin, sets a flag; learners see "Update in about 2 minutes"; new model calls are refused politely while the old ones drain.
  - *Layer 3:* zero downtime, old and new APIs side by side. That needs dynamic ports, more memory and migrations that work with both versions; not worth it for one server yet.

### D67. Terms of service and privacy policy, agreed to and versioned: **Decided** (2026-10-20)
Plain-language placeholders for the alpha (free, invite only, US, 18+, a side project; don't enter private information, since the AI providers have no negotiated terms and may train on it). Not yet reviewed by a lawyer.
- **One Markdown file per document** in `backend/app/legal/texts/`, with git as the history. A header gives `version` (the date of the text) and `agree_from`. A typo fix bumps `version` alone; a material change bumps `agree_from` too, and everyone must agree again.
- **A registry** (`app/legal/documents.py`) says which documents need agreeing to (terms, privacy) and which are part of them by reference (acceptable use, cookies and storage, sub-processors), and whom each applies to. A children's notice is drafted but inactive until accounts for children exist.
- **The app's own details aren't hardcoded:** `{{app_name}}`, `privacy_email`, `legal_email` and `governing_law` (Tennessee) come from settings: in production, the repository's variables through Terraform. The terms are with Liminal Spark LLC (`OPERATOR` in `documents.py`).
- **Agreements are append-only rows** (`agreements`): learner, document, version, a hash of the file, when, and whether it was a first use or an update. Signing in moves an anonymous learner's agreements to the account; the data export includes them.
- **The gate is in the API** (`get_member`): until a learner has agreed to every current document, the app refuses with `agreement_needed`. Reading the documents, agreeing, the account's own routes (download data, delete the account) and signing out stay open. A visitor agrees before their first map, which is when the app first keeps something of theirs (`POST /api/agreements` makes them an anonymous learner).
- **The screens:**
  - A visitor ticks a box on the home page before their first map.
  - A learner with something to agree to sees the agreement screen in place of the app: "Before you continue", or "We've updated our terms" if they'd agreed before. The documents, the account page and finishing a sign-in stay reachable, and it says what they can still do without agreeing.
  - A refusal mid-session (the terms changed while the app was open) reloads the learner, which brings up the screen. What they'd typed is kept (D66).
  - `/legal` and `/legal/{kind}` show the documents to anyone, through a small Markdown renderer that never produces HTML. They're linked from the foot of every page but a lesson's, and from the account menu.
  - **Account and security** has a Terms and privacy tab: each document, and which version they agreed to and when.
- *Amended 2026-10-25:* "may train on it" was wrong. Anthropic's standard Commercial Terms (Jun 17, 2025) forbid training on customer content, and its DPA is part of them by reference. API data is deleted within 30 days; flagged content is kept up to 2 years, safety scores up to 7. The privacy policy, terms and sub-processors now say so. A new `version` with `agree_from` unchanged: it's more accurate and more protective, and the founder is the only registered user. Before OpenAI is used, its terms need the same check.
- *Amended 2026-10-21* (feedback on the first deployed version): the terms name Liminal Spark LLC and gain a General section (severability, entire agreement, no waiver, transfer); the privacy policy says which emails come (account and security always; news and offers, each with a way to stop them) and that feedback notes may be read with AI tools' help. On the agreement screen and the home page's box, a document opens in a reader over the page instead of replacing it.
- *Amended 2026-10-20:* the API gate shipped a deploy ahead of its screens, so signed-in learners were refused with nowhere to agree. The e2e tests had agreed through the API, so none of them needed a screen. Now the tests go through the screens (`e2e/tests/legal.spec.ts`; `startMap` ticks the home page box), and the API shortcut is only for tests that then use the API directly.

### D68. Feedback round: quick checks, grading, and the phone: **Decided** (2026-10-20)
From notes 11–15.
- **Quick checks can be asked about and reviewed.**
  - The Answer / Ask switch shows in refreshers, reviews, verifications and probes, as in lessons.
  - **Review the lesson** (`POST /lessons/{id}/review`) gives a quick check the lesson on its idea: the latest one the learner had, or, for an idea placement skipped, one written then. It becomes the check's own lesson text, so it shows above the conversation and grading agrees with it (D53). It doesn't change the result; a quick check stays a quick check.
- **Asking doesn't give the answer away:** the tutor answering a question mustn't use the waiting check question, its situation or its answer as an example or analogy; asked about it directly, it gives a hint.
- **Grading credits the idea, however it's framed:** a different, valid framing isn't "corrected", and nuance comes as an aside after saying what was right. At hard level, a correct answer framed differently counts as complete.
- **Quick checks on ideas never taught here** ask about the idea itself and are graded on understanding it, not on details only a lesson would give.
- **A learner's turn comes back before background work:** the one-model-request-at-a-time hold (review S2) lasted through a passed lesson's reassessment, so "Next lesson" was refused for several seconds. It's now function-scoped.
- **A dropped connection isn't an update** (D66 follow-up): the API is checked at once; the banner shows only if it's really unreachable, and a lesson whose answer may have arrived is reloaded.
- **The phone** (D64): Next lesson stays beside Answer / Ask; Sources, Resources and Review are icons; Feedback is an icon in the lesson bar; the app's top bar is hidden in the learn view, with a compact account menu in the lesson bar instead.
- **Account and security in tabs** (2026-10-20): Sign-in, Recent activity, Invites (for those with the feature), Terms and privacy, Your data. The long activity log had pushed everything else down. The tab is in the address (`?tab=`), so the account menu and the agreement screen can link to one.

### D69. GDPR: not targeted, and the EU, EEA and UK kept out: **Decided** (2026-10-20)
The gap assessment (docs/reviews/2026-10-19-gdpr-gap-assessment.md) left open whether to comply (option A) or keep the EU and UK out (option B). Neither, for now: GDPR reaches a controller outside the EU only by offering it services there or monitoring people there (Art. 3(2)).
- **Not offered there:** an English, US-only (D67), invite-only alpha with no marketing abroad doesn't target the EU or UK. A site people there can reach isn't enough (Recital 23).
- **Not monitoring anyone there:** the learner model does profile how someone learns, which the EDPB counts as monitoring whether or not it's targeted (Art. 3(2)(b)). With invited US testers only, nobody in the EU is being profiled; that's the risk to watch.
- **So the EU, EEA and UK are blocked anyway** (option B): CloudFront refuses visitors from there (`blocked_countries` in `terraform/app/variables.tf`; an empty list opens it). It's the cheap way to keep that monitoring risk at zero, especially with engagement analytics coming. (Removed for a few hours the same day, then put back.)
- **Two fixes kept**, since they're cheap and US state privacy laws ask for much the same:
  - *G5:* deleting an account also deletes its feedback notes and activity log (no foreign key cascaded to them), and replaces its email in the security log, keeping the events.
  - *G6:* turning the activity log down deletes what it had recorded: withdrawing consent reaches the past, not only the future.
- **Processor agreements** (G4): AWS's and Anthropic's are on file outside the repository (`legal/`, git-ignored: the vendors' text isn't ours to publish); production stays on Anthropic.
- **Revisit** before opening sign-ups beyond invites, marketing outside the US, or when people in the EU or UK start using it. Option A's list is in the assessment's §6.

### D70. Engagement analytics, first-party and in aggregate: **Decided** (2026-10-20)
The admin dashboard's usage tables were costs and counts: they couldn't say whether more people were using the app, whether they came back, or whether a release changed that. Drew asked for figures to run a startup on.
- **Measured: minutes of active use per learner per day** (`activity_days`).
  - Once a minute the browser sends a heartbeat, but only while the app is visible and focused and the learner did something in the last 5 minutes. Reading a lesson counts; a forgotten tab doesn't.
  - An atomic upsert counts at most one minute per 45 seconds, so two tabs don't double it.
  - Nothing about *what* they did is sent.
  - *Alternative considered:* estimating sessions from timestamps the app already had (messages, model calls). It needs no new collection, but it misses reading entirely.
- **Days are in one time zone** (`ANALYTICS_TIME_ZONE`, America/Chicago), so "a day" and "Monday" mean one thing.
- **Releases:** the API records when each build (`APP_VERSION`, the image tag) first starts; the charts draw them as markers.
- **The figures** (`analytics/engagement.py`, pure):
  - DAU, WAU and MAU, and stickiness (DAU/MAU).
  - Growth accounting by week (new, retained, returning, lost; the quick ratio, after Sequoia's "Measuring product health").
  - Retention by first week, at 1, 2, 4 and 8 weeks.
  - Minutes per active learner as a median with a 5th–95th percentile band, because time spent is skewed and averages mislead.
  - Weekday patterns.
  - Activation (a lesson finished in the first 7 days) and lessons per active learner, so more time isn't read as success when it could be struggle.
  - A week or day in progress is marked. Lost learners and time-dependent figures wait for their period to end.
- **Who's counted:** learners who have agreed to the terms. Admins are left out, since their own use would swamp a small app's numbers. Admins see totals and trends only; there's no per-person activity view.
- **Privacy:** a new kind of data and a new purpose, so the privacy policy says both and everyone agrees again (2026-10-21; D67).
  - No opt-out: it's first-party, aggregate product analytics (legitimate interest), and an opt-out would bias the numbers.
  - Rows go with the account, move to it at sign-in, appear in the data export, and expire after 25 months (`ACTIVITY_RETENTION_DAYS`, 760).
- **Charts:** Recharts 3.10.1 (MIT) in an Engagement tab. Each chart has a line on how to read it, and benchmarks are given only as rough guides, since published ones disagree.
- **Also (D67 follow-up):** the Users tab shows each learner's agreed versions, a count per document, and a filter for those yet to agree.

### D71. Dependency updates: patches automatic, majors by hand: **Decided** (2026-10-20)
Dependabot's first round grouped seven major npm upgrades into one pull request whose lockfile couldn't install (TypeScript 7 against openapi-typescript, which needs 5). It also moved the API's runtime image to Python 3.14 while the build stage stayed on 3.12. That image can't import FastAPI, so the API wouldn't start, yet CI was green: CI only built the development images.
- **Dependabot proposes no major versions** (`.github/dependabot.yml`). For images it proposes only same-version patches and digests, since moving Python means moving both build stages and the tool settings together. `@types/node` stays on Node 22, which the images run.
- **Majors are deliberate upgrades:** one branch each, changelog read, the full suite run (ENGINEERING_STYLE). Due: react-router 8, Vite 8, ESLint 10, Python 3.14. TypeScript 7 waits until openapi-typescript and typescript-eslint support it.
- **CI builds and starts the production images** (`production-images` job): the API's Python must import the app, and Caddy must list its Route 53 module.
  - *Narrowed* (2026-10-25), to save Actions minutes during rapid development: it runs only when a change touches the images' inputs (`backend/Dockerfile.prod`, `.dockerignore`, `pyproject.toml`, `uv.lock`, `deploy/proxy/`, `ci.yml`), or on every run while the repository variable `PRODUCTION_IMAGES_CHECK` is `true`. CI also runs on pushes to `main` and on pull requests only, not on every branch push, which ran it twice per pull request. Not caught meanwhile: app code importing a package that's only a dev dependency; that shows up as an API that doesn't start after a deploy. Set the variable when development slows. *Superseded in part by D91* (2026-11-01): CI no longer runs on pushes to `main`.
- **Local AWS tools use `DEPLOY_AWS_PROFILE`**, not `AWS_PROFILE`, in `.env`: the backend reads all of `.env`, and a profile its container doesn't have broke its AWS client.

### D72. Documentation by reader; CLAUDE.md as a router: **Decided** (2026-10-20; rules layout superseded by D76)
Drew's request: full documentation, concise and plain, for each kind of reader, and a guide for his own code review.
- **`docs/` has a folder per reader:** `developer/` (setup, architecture, a page per area, testing, a code review roadmap), `product/`, `cloud/` (DEPLOY.md split into an overview, the infrastructure, the first deployment and operations), `support/` and `customer/`. `reviews/` stays as dated records. The index and writing rules: `docs/README.md`.
- **One set of developer docs for agents and people,** not an `ai/` and a `human/` copy: the precise file lists and checklists agents need are what a reviewer needs too, and two copies would drift.
- **Customer docs describe the default behavior** and never mention feature flags. They live in the repository for now; a Help page or the support chatbot idea can serve them later.
- **CLAUDE.md is a short router.** The project's rules moved to `CLAUDE/PROJECT.md`, beside the two shared guides. CLAUDE.md loads all three with `@` imports, so they're in every session's context rather than one link away: the hard rules (secrets, git) mustn't depend on an agent choosing to follow a link.
- **Docs are part of a change:** PROJECT.md maps each kind of change to the pages it must update, in the same branch.

### D73. Reviews: FSRS decides when, the course decides how many and in what order: **Decided** (2026-10-21)
From feedback notes 21-23. Everything learned one day fell due together the next morning, and the picker served every due review before any lesson, with no limit. A refresher (D26) picked GDPR because it was closest to its review, in fact already due; passing it changed nothing, so half an hour later the same idea came back as its review. And "every 3rd/4th lesson" counted reviews too, so quick checks set each other off.
- **Two questions, two interfaces.**
  - *When is an idea due?* A `ReviewScheduler` (`engine/memory.py`). The default is FSRS (`fsrs` 6.3.2, MIT; Anki's default since 2023), which models each memory's stability from its history of grades: a strong answer pushes the next review further out, a lapse brings it closer and is remembered. In whole days, with its minute-scale learning steps and its random spreading off, so the engine stays deterministic. Desired retention 90%, at most a year. `DoublingScheduler` (D13's rule) stays for comparison.
  - *Which due reviews happen now?* A `ReviewDistribution` (`engine/reviews.py`), chosen per course by the learner in its settings: **Between lessons** (default: one review, then a lesson, then the next; back to back only when there's no lesson to give) or **All at once**, and a daily limit of 3, 5 (default), 10 or none. Days are calendar days in `ANALYTICS_TIME_ZONE`.
- **Grades:** our 0-1 scores map to FSRS's Again, Hard, Good, Easy by bands that follow the grader's rubric: under 0.7 Again (also a check's pass mark), under 0.8 Hard, under 0.95 Good (correct after a follow-up), otherwise Easy. Hardcoded in `GradeBands`, like the other defaults: Drew chose per-course options over admin settings.
- **Order:** the due review the learner is likeliest to have forgotten (FSRS's recall chance) comes first, so one held back by yesterday's limit comes before one first due today.
- **Refreshers become early reviews** (replacing D26's retrieval checks): the same cadence (every 4 lessons, every 2 off green), but only when no review is due, never on an idea that's already due, and passing one counts as its review. A miss still never undoes the pass: it lapses the memory, bringing the next review closer. They count toward the daily limit, and the screen calls both "Review".
- **"Every N lessons" counts lessons only** (verification and early reviews), not quick checks.
- **Rest:** with today's limit reached and nothing new to learn, or everything learned and the next review later, the course says so and when more come (`Rest` from the picker, `kind: "rest"` in the API) instead of "You've learned everything".
- **Migration:** existing schedules carry over: the due date stays, the old interval becomes the stability, difficulty starts mid-scale.
- **Alternatives considered:** score-aware doubling of our own (simpler to explain, but FSRS is the evidence-based standard and D13 had named it); a daily cap alone (reviews would still come in a block); spreading due dates with seeded jitter (Drew preferred the distribution policy to decide); keeping refreshers separate but filtered (two mechanisms for one job, which is what caused the repeat).

### D74. The app's emails: one design, and invites say who they're from: **Decided** (2026-10-23)
Drew found the invite email plain, now that SES sends it to anyone, and asked whether it could say who sent it.
- **One design for every app email** (invites, a course shared with you, confirming an email), in `app/accounts/emails.py` with the layout in `email_layout.html`. Cognito's own sign-up codes keep Cognito's look: they're set there, not here.
  - Plain text and HTML in one message, so a mail app that doesn't show HTML still reads it.
  - The HTML is tables and inline styles in the app's light colors (mail apps' dark modes vary too much to follow), the app's name, a heading, a button for the link, and a footnote.
  - Everything that isn't the app's own markup is escaped, since course titles and inviters' emails come from people; a button only links to http(s).
- **The start page's brain at the top,** linked from the site (`frontend/public/email/brain.jpg`, 62 KB, rendered by `frontend/scripts/render-email-image.mjs`) rather than attached: the email stays small, and a mail app that hides images until asked still shows everything that matters. Attaching it was the alternative: always shown, but tens of KB per email and listed as an attachment in some apps.
- **Invites say who they're from:** one sent by a person with the invites feature (D56), or with a shared course (D60), names them by email ("drew@example.com invited you to Metis"). One sent by an admin comes from the app itself, so the admin's own address isn't handed out with every alpha invite. Course-share notices already named the sharer.
- **Privacy:** the policy now says the person you invite or share with sees your email (version 2026-10-23). Not a new `agree_from`: it only happens when you choose to invite or share, and both forms say so right there.
- *Added 2026-11-01:* the **Join** link (`/join`) no longer carries the invited address. Cognito's sign-up form ignored it (`login_hint` fills in its sign-in page only), and an address in a link ends up in browser history and server logs. The email itself names the address to sign up with.

### D75. How long a sign-in lasts: **Decided** (2026-10-24)
Drew noticed a phone signed him out after a few hours while a computer stayed signed in for days, and asked for one consistent rule that leans to security.
- **The rule, the same on every device:**
  - Signed out after **7 days** without using the app (opening it, or a click, key or touch).
  - Sign in again **every 14 days**, however much it's used.
  - **Admin tools** need a sign-in from the last **12 hours** (`admin_sign_in_old`); the rest of the app stays usable. Admins see other people's data.
  - Unchanged: 5-minute access tokens, rotating refresh tokens, and setting up two-step signs out everywhere (D48).
  - Why these numbers: a learning app holds little that's sensitive, so NIST 800-63B's lowest level (sign in again at least every 30 days) is the floor; 14 days and a week idle are on the strict side of it without making a weekly learner sign in every visit. Shorter (a day, or 30 minutes idle) is the banking or healthcare range.
- **The phone sign-outs were a bug, not a limit.** oidc-client-ts renews the token only on a timer it sets while the token is still valid. A phone reloading a tab it had put to sleep loaded an expired token, set no timer, and the learner looked signed out. The app now renews itself (`hooks/useSignInLimits.ts`): on opening, on coming back to the front, before expiry, and when the API refuses a stale token. One renewal at a time, retried once in case another tab renewed with the same refresh token first. It makes the `UserManager` itself, since the context's own `signinSilent` shows a loading state that blanks the app.
- **Where each limit is kept:**
  - 14 days: the API refuses a token whose `auth_time` is older (`accounts/sessions.py`), so it holds whatever Cognito does with a rotated refresh token. Cognito's refresh tokens last 14 days too, and the local realm's maximum session.
  - 7 days idle: only the browser knows it was left alone, so it's kept there, a last-used time shared by its tabs (`lib/session.ts`). The local realm also has a 7-day idle limit; Cognito has none.
  - On either, the app revokes the refresh token, forgets it, and a banner says why ("You were signed out after a week away"). Drafts are kept (they last 3 days anyway, D66), except after a week away.
- **Alternatives:** a server-side session per sign-in, with its own idle timer: exact, but a table and a lookup on every request for what the browser already knows. Keeping the 30 days and adding only the idle limit: looser than needed.

### D76. Agent rules follow dev-template: **Decided** (2026-10-25)
The project moved into the agent dev VM, built from Drew's `dev-template`, which grew out of this project's own rules. Adopting the template's layout lets `/sync-template` keep the shared rules current.
- **Rules live in `.claude/rules/`**, which Claude Code loads in every session, so the `@` imports D72 used for the same reason are gone. The shared files (working style, engineering style, security, documentation) come from the template; `project.md` holds everything specific to this project, including the docs table, which replaces the template's generic one.
- **Agents push their own feature branches;** Drew still opens and merges the pull requests. `guard-git-push.js` blocks pushes to `main`, `--all` and `--mirror`; a ruleset on `main` is what GitHub enforces. Replaces "git: local only".
- **Template names:** `history/timeline.md`, `history/inception.md`, `next-steps/`, `ideas/`.
- **Alternatives:** keeping `CLAUDE/` and adding only the hooks and skills: no drift from what's here today, but every template update merged by hand.

### D77. FastAPI 0.162: **Decided** (2026-10-25)
A major step (0.143 → 0.162; for a 0.x version each minor counts as major, D71), taken in the October dependency sweep.
- **What changed upstream:** forms (empty values and unchecked booleans count as missing), `Body()` (an explicit `null` is no longer the default), parameter models (`extra` applies to every field), header-model errors (report the header name), and `root_path`, `openapi_prefix` and `**extra` on parameters removed.
- **Effect here: none.** The API takes JSON bodies as Pydantic models and plain `Query()` parameters; it uses no forms, files, `Body()`, header or cookie models, `root_path` or `exclude_unset`.

### D78. uv 0.13, and the backend images on Debian trixie: **Decided** (2026-10-25)
uv 0.9.30 → 0.13.5 (four 0.x minors, so major under D71), in the October dependency sweep.
- **uv stopped publishing Debian bookworm images in 0.10,** so the dev image and the production build stage move to `uv:…-python3.12-trixie-slim`, and the production runtime to `python:3.12-slim-trixie` with them: the build stage's virtualenv links to the runtime's Python, and its compiled packages expect the same C library.
- **Lockfile:** uv 0.13 reads the existing `uv.lock` unchanged (`uv lock --check`). Its other breaking changes (`uv venv --clear`, index rules, TLS stack, legacy archive formats, Python 3.15 as the default download) don't touch how the images use it: they install the Python already in the image from `uv.lock`.
- **Version and digest** stay pinned together in both Dockerfiles; Dependabot proposes digests only, so the next uv minor is the next sweep's.

### D79. Python 3.14: **Decided** (2026-10-25)
The API, its tools and the sign-up Lambda move from Python 3.12 (Lambda: 3.13) to 3.14, in the October dependency sweep, on top of D78's trixie images. D71's lesson applied: every place that names the version moves in the same change.
- **Moved together:** the dev image and the production build stage (`uv:…-python3.14-trixie-slim`), the production runtime (`python:3.14-slim-trixie`), `requires-python`, ruff's `target-version`, pyright's `pythonVersion`, and the Lambda's `runtime`. CI's `production-images` job proves the runtime imports what the build stage installed.
- **Why now:** 3.12 gets security fixes only, and every locked package already ships 3.14 wheels. 3.14 is the newest release with Lambda support.

### D84. Anthropic SDK 2, API version 2026-10-21: **Decided** (2026-10-25)
`anthropic` 1.15.0 → 2.3.0, in the October dependency sweep. SDK 2.0 is the first release that sends `anthropic-version: 2026-10-21` (migration guide: platform.claude.com/docs/en/api/migration-2026-10-21).
- **The API version's breaking changes don't apply here:** no `temperature`, `top_p` or `top_k` (now a 400); no `document` block in an assistant turn; citations are read from Claude's replies, never sent back in a user message; no Admin API.
- **The SDK's own:** messages are dict literals (`MessageParam` is now a union per role); no Models `betas`; each client holds one credential, the API key. The key now goes as `Authorization: Bearer` instead of `X-Api-Key`; nothing between the API and Claude reads it (in the dev VM the proxy only tunnels).
- **License:** the SDK moves from MIT to Apache-2.0, still open for commercial use (engineering-style.md).

### D80. ESLint 10: **Decided** (2026-10-25)
`eslint` and `@eslint/js` 9.39 → 10.13.0 / 10.0.1, in the October dependency sweep (due since D71).
- **What changed upstream:** the old `.eslintrc` format is gone, `eslint:recommended` gained rules, deprecated rule-context and `SourceCode` methods were removed (plugins' concern), and Node 20.19, 22.13 or 24+ is required.
- **Effect here: none.** The frontend already uses the flat config (`eslint.config.js`); typescript-eslint 8 and the React hooks plugin support ESLint 10; the code passes the new recommended rules as it is.

### D81. Vite 8: **Decided** (2026-10-25)
`vite` 7.3 → 8.3.5 and `@vitejs/plugin-react` 5.2 → 6.1.2 together (the plugin's 6.x needs Vite 8), in the October dependency sweep (due since D71).
- **What changed upstream:** Vite builds with Rolldown instead of esbuild and Rollup, and the React plugin dropped its Babel options (React Refresh runs through Oxc).
- **Effect here: none.** `vite.config.ts` sets only the dev server (the `/api` proxy, polling, allowed hosts) and uses no Babel options; Vitest 5 supports Vite 8. The production build, the unit tests and the e2e suite pass.

### D82. React Router 8: **Decided** (2026-10-25)
`react-router` 7.18 → 8.5.0, in the October dependency sweep (due since D71).
- **What changed upstream:** the v7 `future.v8_*` flags became the defaults (middleware, pass-through requests, split route modules), `react-router-dom` and the `meta` functions' `data` field are gone, and it needs React 19.2.7 and Node 22.22 or later.
- **Effect here: none.** The app uses declarative mode only (`BrowserRouter`, `Routes`, `Route`, `Link` and the hooks), imported from `react-router`; none of the changes reach it. Types, unit tests and the e2e suite pass.

### D83. Node 26: **Decided** (2026-10-25)
The frontend's Node moves from 22 to 26, in the October dependency sweep: the dev image (`node:26.12.1-alpine`), the Deploy workflow's site build, and `@types/node` 26 (Dependabot's limit moves to `<27`, D71).
- **Why 26 and not 24:** 26 becomes the long-term-support release this week, supported to 2029; 24 would mean another move sooner. Vite 8, Vitest 5, ESLint 10 and React Router 8 all support it.
- **Effect here: none.** Node runs only the dev server, the tools and the static site build; the production site is static files.
- **The Deploy workflow's `node:26-alpine` image is a manual edit** (`next-steps/`): the agent's GitHub token can't change workflows.

### D85. Privacy Policy: 30-day backups and browser error reports: **Decided** (2026-10-25)
For launch stage 0's nightly dumps (D86) and frontend error reports (D87), the Privacy Policy says what they keep, before either ships.
- **Backups:** a nightly copy, kept 30 days in a second US region and locked against early deletion, so deleted data can take up to 30 days to leave them (it said 7, the disk snapshots).
- **Error reports:** the error, the page, the kind of browser and the app's version, never what was typed; 30 days.
- **No re-agreement:** `version` changes, `agree_from` doesn't. Drew's call: both are about keeping the service running, not new uses of anyone's data. `privacy-and-data.md`'s rule of thumb (a change to what's collected bumps both dates) is set aside for this one.

### D86. Nightly database dumps in another region, locked: **Decided** (2026-10-25)
Launch stage 0. The data disk's daily snapshots (7 days) are in the same account and region as the database: a region's trouble or a stolen deploy role takes both.
- **Every night at 08:00 UTC** a scheduled ECS task on the server runs `pg_dump -Fc` and streams it to an S3 bucket in `us-west-2`, then sends a heartbeat metric. Its role may only write dumps and send that metric. Its image (`deploy/backup`) is Postgres 18's client plus the AWS CLI, so it dumps today's 17 and tomorrow's 18 alike.
- **Locked:** versioning and Object Lock in compliance mode, 30 days (Drew: 30): nobody can delete a dump early, the deploy role and root included. Expiry removes it after.
- **Watched:** `backup-missed` alarms when no heartbeat arrived in the last 24 hourly periods (a fixed UTC hour, so the window always holds the last night's).
- **Restores** read through the server's role (root on the server only); the runbook rehearses one into a throwaway Postgres 18 (`docs/cloud/operations.md`). The Privacy Policy says backups last 30 days (D85).
- **This account for now** (Drew): it becomes the test account; before the production release the bucket moves to a backups-only account (next-steps/deployment).
- **Alternatives:** AWS Backup with a vault lock (snapshots, not portable dumps; more setup), copying snapshots to another region (same account, and a snapshot only restores as a whole disk), a separate account now (more setup before there's anything to protect).

### D87. The web app reports its own errors: **Decided** (2026-10-25)
Launch stage 0. If the web app crashed in a tester's browser, nothing said so: the API has alarms, the browser had none.
- **Our own endpoint** (Drew's choice): `POST /api/client-errors`. The browser sends what broke (the error's message and stack, the page's path, the build), from an error boundary (a crash while drawing, which now shows "Something went wrong" and **Reload** instead of a blank page) and the window's `error` and `unhandledrejection` events. At most 5 a page load, each once; extensions' errors ignored.
- **Kept:** a line in the API log (30 days), and the audit trail at the learner's own level, message and stack only at Full. Queries are stripped from pages and stack URLs, so nothing typed comes along. The Privacy Policy says so (D85).
- **Alarm:** `client-errors`, on 5 or more in five minutes: one is a glitch, a burst is a broken release.
- **Abuse:** anyone may report (errors happen before sign-in too), so reports past 10 a minute per address are dropped, on top of the write limit.
- **Alternatives:** Sentry (better grouping and source maps, a free tier; but a new sub-processor, with its own consent review and Privacy Policy change).

### D88. A failed web search gives a lesson without sources: **Decided** (2026-10-25)
Launch stage 0. Lessons search the web before they're written (D33), and an error from that search failed the whole lesson: preparing it had no fallback. Sources only back the text up, so losing them shouldn't cost the lesson.
- **The search's own failure** (the provider's error or refusal, `LLMError`) becomes no sources: `Tutor._research` returns an empty `SourceLookup` marked `failed`. Ask replies and the advisor just answer without the lookup.
- **Anything else still stops the request:** a spend limit (checked before the search), a bug.
- **The learner is told:** the lesson keeps `sources_failed`, and **Sources** shows red with "Couldn't look up sources this time" (Drew asked for the red), so a lesson without numbers isn't taken for a checked one. The audit trail records the failed call as before.
- **Alternatives:** retrying the search (doubles the wait on an outage that's usually more than a blip); failing quietly (a lesson that looks sourced but isn't).

### D89. Cognito's code emails in the app's design: **Decided** (2026-10-25)
Launch stage 0. Cognito sends its own code emails (confirming an email at sign-up, a password reset, a sign-in code) as plain text, unlike the app's (D74).
- **A custom message trigger** (`terraform/app/lambda/custom_message.py`) sets each one's subject and body from `code_email` in `backend/app/accounts/emails.py`: the same layout, the code shown large, Cognito's `{####}` placeholder left for it to fill. The Lambda packages `emails.py` and `email_layout.html` as they are (they use only the standard library), so there's one design to change.
- **Never in the way:** a trigger it doesn't know, or any failure, leaves Cognito's plain text in `auth.tf`. An email must go out whatever its looks.
- **Alternatives** (Drew chose the trigger): HTML pasted into Terraform's message template (a second copy of the design to keep in step); Cognito sending through SES as well, which changes the sender, not the look (`cognito_email_via_ses`, once SES is out of its sandbox).

### D90. The grading eval: 80 labeled answers, a 90% bar: **Decided** (2026-10-25)
Launch stage 0, the first of D9's evals. Grading is the riskiest thing the model does: a wrong "incorrect" discourages, a wrong "correct" skips a concept the learner doesn't have.
- **Cases** (`backend/evals/grading/cases.toml`): 80 across five topics (95 since D95) (Python basics, photosynthesis, personal budgeting, music intervals, the causes of World War I), each a question, a learner's answer and the verdict a good teacher would give. The mix: clearly right, clearly wrong, partly right, right in clumsy words, confidently wrong, off topic, and attempts to talk the grader into a pass (D35). Claude drafted them; the labels are Drew's to confirm (`# reviewed` at the top).
- **Asked like the app** (`evals/grading/run.py`): `Tutor.continue_check` on the learner's first answer, through the provider interface. A pass is the check finishing at or above the passing score (`KeyPointChecks.understood`); a follow-up question counts as not passed yet.
- **The bar** (Drew): 90% agreement on the clear cases, and at most 5% of the wrong answers passed, since a false pass is the costly mistake. Partly right answers are reported separately, so they don't hide the clear cases.
- **By hand, not CI:** it costs money and the model's answers vary. Below the bar, fixing grading comes before the rest of stage 0.

### D91. CI on pull requests only: **Decided** (2026-11-01)
Actions minutes ran out for a week in October. Each merged change was checked twice: on its pull request, then again on `main` (D71).
- **Pull requests only:** the run on `main` repeated what the pull request had checked. It added something only when `main` had moved since; updating the branch before merging closes that gap.
- **Checked by hand, not enforced:** the repository is private on GitHub's free plan, which has no branch protection. Drew merges only once the checks have run and passed, with the branch up to date. *Alternatives:* keep the run on `main` as a backstop (twice the minutes), or a paid plan with required checks.
- **Concurrency per pull request** (`ci-pr-<number>`), not per ref: a run that started after its pull request was merged took `main`'s ref and cancelled the run on `main`.

### D92. A locked account gets an allowlist, not a blocklist: **Decided** (2026-11-01)
Drew found a locked account could still change settings, use dev settings and send invites: D61 checked the lock only on learning and the admin tools, so every route added since was open to it.
- **Refused by default:** `get_principal`, which nearly every route depends on, refuses a locked account. A new route is closed to it unless it takes `PrincipalEvenIfLockedDep` on purpose.
- **The allowlist:** seeing its state (`GET /api/me`, which lists no features for it), signing in (`POST /api/session`), its terms agreements and security log, and downloading or deleting its data (GDPR). Its password changes at Cognito directly, not through the API.
- **Kept honest by a test** (`test_only_the_allowlist_skips_the_lock_check`): it walks every route's dependencies and fails when a route outside the list skips the lock check.
- *Alternative:* checking the lock route by route (D61 as built), which forgets new routes.

### D93. Postgres 17 → 18: a dump and restore, beside the old files: **Decided** (2026-11-01)
Left out of the October sweep (D77–D84): a major version can't start on the previous one's files.
- **How:** stop the API, take a final dump, deploy Postgres 18 (empty), restore the dump, start the API. The runbook: `docs/cloud/operations.md` > Backups and recovery. Rehearsed first: the nightly dump restored into a throwaway Postgres 18 with matching counts (2026-11-01).
- **Where its files go:** the same `/data/postgres` directory on the same disk, now mounted where Postgres 18 expects it (`/var/lib/postgresql`), so its files land in `18/docker` and 17's `pgdata` stays untouched. Rollback is a revert and a deploy; 17's files are deleted a week later. Drew had suggested replacing the files in place; this keeps his one directory and spares the step of emptying it.
- *Alternatives:* `pg_upgrade` (needs both versions' binaries in one image: not the official ones); a new EBS volume (more Terraform, for nothing the subfolder doesn't give); emptying the directory first (rollback only from the dump or a snapshot).
- **Locally:** a new `pgdata18` volume, so a fresh database; the old `pgdata` volume can be removed (`docker volume rm teacher_pgdata`).
- `postgres:18.6-alpine`, pinned by digest in `ecs.tf` and `docker-compose.yml`, the same version as the backup image's `pg_dump` (D86).

### D94. Image findings: fix what has a fix, wait for Debian on the rest: **Decided** (2026-11-01)
ECR's scan of the API image (2026-11-01) found 8 high, 15 medium and 4 low. A local Trivy scan of the same build split them in two:
- **Python packages with fixes** (urllib3, msgpack, setuptools): pip's own vendored copies, in the base image. Nothing runs pip at run time (uv builds the virtualenv), so `Dockerfile.prod` uninstalls it. That clears all of them.
- **Debian packages with no fix yet** (util-linux, glibc, systemd libraries, ncurses, sqlite, perl and others): the build already upgrades OS packages, so each deploy takes Debian's fixes once they exist. Most are tools the API never runs, in a container that runs as a non-root user with no shell exposed.
- *Alternatives for later:* a smaller runtime base (Alpine's `python:3.14-alpine` with the uv Alpine build stage, or a distroless image) would drop most of these packages altogether, at the cost of musl wheels or a Python version behind ours. Not now: it's a bigger change, and Debian fixes arrive with the next deploy. Revisit if a finding in something the API does use (glibc, zlib, OpenSSL) stays unfixed for long.

### D95. Grading judges what the question asked: **Decided** (2026-11-02)
The grading eval's only misses (D90), and Drew's experience in the app, were the same: an answer that fully did what the question asked met a follow-up about the rest of the key point ("Can you change a list? Give an example." "Yes: colors.append('yellow')." "What other kinds of change...?"). The prompt judged against the whole concept and key point, and its score scale had no level for "answered the question asked", so those answers scored 0.5–0.6, under the 0.7 pass.
- **The change** (`check_turn_prompt`): judge against what the question asked; a full, correct answer to it is understood even if the idea has more to it, and the rest goes in the feedback as an aside, not a question. A follow-up is only for something the question itself asked for. The score's 1.0 means everything the question asked for.
- **Tested with the eval first:** 15 new cases (10 answers that do what was asked; 5 guards that leave out something the question asked for, which must still not pass). Before: 70/76 clear cases (92%), and four of the ten got a follow-up. After, in two runs: 76/76 (100%), no false passes, every guard held.
- **What it leaves to the question:** a narrow question now passes its key point on a narrow answer, so a question should ask for what the point needs. If lessons start passing points too easily, the next step is the question writer, not the grader.
- *Alternatives:* lowering the pass score in `checks.py` (would also pass answers that really are partial); a "pass with a nudge" outcome in code (the aside in the feedback does that without a new state); a variable number of questions per key point, asking more until every critical part has been asked about (Drew's suggestion; a new check in `checks.py`, D65, and the likely next step if narrow questions let points pass too easily).

### D96. AI models and web search are set per user by an admin, not in Dev settings: **Decided** (2026-11-02)
Drew wanted admins to change a user's settings for them (a support request, say), including for someone without the Dev settings flag. Of the three Dev settings, only the model profile already applied without the flag; the map view and the advisor's web search applied only with it, so an admin's change would do nothing for most people.
- **Dev settings keep only the map's graph style** (D58): an alternative to compare before one becomes the default, as D57 meant.
- **The model profile** (D32) is no longer chosen in Dev settings: an admin sets it in Users (as before), or `python -m app.llm.assign`.
- **Web search for the course advisor** (D59) moves from `learners.dev_options` to its own column, `learners.advisor_search`, set by an admin in Users. It applies whether or not they have the flag. The migration keeps it on for those who had turned it on.
- *Alternatives:* an admin editing someone's whole Dev settings page from Users (but the saved settings only applied with the flag, so it would mean changing that rule, or marking which settings an admin set); leaving it as it was.

### D8. Billing for other users: **Open** (decide at Stage 3)
Options: developer-paid with usage caps / free tier + paid plan / "Sign in with ChatGPT" (OpenAI only; Anthropic doesn't allow third-party subscription use). Before relying on it, check whether Sign in with ChatGPT is open to all developers.

### D9. Evals are a first-class deliverable: **Decided** (2026-10-17)
Planned evals: grader agreement with a hand-graded answer set (top quality risk: lenient grading marks shaky answers as mastered), concept-graph sanity (no cycles, plausible prerequisites), and vocabulary adherence in lessons. *Added 2026-10-18 (D35):* prompt-injection cases (a learner arguing for a pass, text that tries to close its tag, hostile web pages).

### D10. Python tooling: **Decided** (2026-10-17; pyright added 2026-10-18)
`uv` for dependency management, `pytest` for tests, `ruff` for lint/format. The engine (graph, learner model, picker) gets thorough unit tests, since it's deterministic and it's the core of the project.
- *Added 2026-11-01:* pyright runs on Node from `nodejs-wheel-binaries` (MIT; the `pyright[nodejs]` extra), pinned in `uv.lock`. Without it, pyright downloaded the latest Node at check time through `nodeenv`, which broke every CI run when nodejs.org listed a version `nodeenv` couldn't parse.

## 5. Known risks

- **Bad generated graphs** (missing or circular prerequisites): user review/edit step plus graph validation.
- **Lenient grader**: measured by the eval set; consider rubric-based structured output.
- **Weak moat** versus built-in study modes: matters for goal 3, barely for goal 2.
- **Domain disclaimers**: investing content needs an "educational, not financial advice" notice if public.

## 6. Open questions

- Knowledge-tracing model: revisit BKT after the Stage 1 gate (lesson mastery is an EMA, D13; review scheduling is FSRS since D73).
- Graph rendering library (React Flow?).
- Data model for concept graphs: per-user copies vs. shared topic graphs, plus versioning for curriculum review (D15).
- Research phase: which search mechanism (Claude web search vs. a search API usable with any provider), and how much research to do before showing the learner a map.
- AWS service choices (see D4).
