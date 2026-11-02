# Model calls

Every call to a language model goes through two packages: `app/tutor` (what to ask, and checking the answer) and `app/llm` (how to reach a provider). Feature code never calls an SDK directly.

## The layers

```mermaid
flowchart LR
    UC["use case<br/>(app/learning)"] --> T["Tutor<br/>tutor/service.py"]
    T -->|"Task.X"| TM["TaskModels<br/>profile → model, effort"]
    T --> M["MeteredLLM<br/>accounts/usage.py"]
    M --> A["AuditedLLM<br/>audit/llm.py"]
    A --> P{"provider<br/>llm/factory.py"}
    P --> AN["AnthropicLLM"]
    P --> OA["OpenAICompatibleLLM<br/>(OpenAI, Ollama)"]
    P --> FK["FakeTutorLLM<br/>tutor/fake_llm.py"]
    T --> R["Researcher (metered, audited)<br/>llm/research.py"]
    R --> AR["AnthropicResearcher<br/>(web search)"]
```

- **`StructuredLLM`** (`llm/client.py`): `generate` takes a system prompt and a prompt and returns a validated Pydantic object. `generate_streaming` is the same, with partial results (used to grow a map as it's drawn, D18).
- **`Tutor`** owns the prompts (`tutor/prompts.py`) and output schemas (`tutor/schemas.py`), and checks every answer before it reaches the engine: graphs must be valid DAGs (one retry with the error fed back), scores must be 0–1, routed concepts must exist.
- **`Tutors`** (`tutor/factory.py`) holds one connection for the app and hands out a `Tutor` per request, on that learner's profile and metered against their budget.
- **`MeteredLLM`** asks `UsagePolicy.may_call_model` first (per-learner daily caps, the anonymous budget, the app's daily budget), then records tokens and cost in `model_usage` (prices in `llm/pricing.py`, checked against Anthropic's pricing page on 2026-10-25; an unlisted model is charged the dearest rate).
- **`AuditedLLM`** records each call in the audit trail at the learner's level (D20, D27): task, model, effort, timing, and at Full the prompt and output.

## What the tutor does

| `Tutor` method | Task | Used for |
|---|---|---|
| `generate_concept_graph` | `map` | Drawing a map from a topic, streamed |
| `score_concepts` | `scoring` | Importance and goal relevance for old maps |
| `write_lesson` | `lesson` | A lesson, its example, new terms and key points, from its sources |
| `write_check_question` | `question` | Quick checks and "More questions" |
| `continue_check` | `grading` | Grading a round, with up to 2 follow-ups. Judged against what the question asked, not the whole key point (D95) |
| `discuss` | `discussion` | Ask mode; may ask for a web search |
| `route_question` | `routing` | Which idea an out-of-order question belongs to |
| `assess` | `placement` | The brief assessment |
| `reassess` | `reassessment` | Continuous placement, after each idea learned (background) |
| `suggest_resources` | `resources` | Practice ideas and links |
| `advise` | `advisor` | The course advisor (D59) |
| `find_lesson_sources`, `find_answer_sources`, `find_advisor_sources` | `research` | Web research for citations (D33) |

## Which model: profiles

`llm/profiles.py` maps each `Task` to a tier (smart or fast) and an effort. **Edit the tables there to change which model does what.**
- `SMART_MODEL` and `FAST_MODEL` name the models (Anthropic defaults: Opus 5.5 and Haiku 5.5).
- Profiles: `mixed` (default: smart for maps, lessons, grading, placement and research; fast for the rest), `smart`, `fast`.
- Who gets which: `DefaultOrOwn`. A learner's own profile (`learners.model_profile`, set in Dev settings, by an admin, or with `python -m app.llm.assign`) wins over `MODEL_PROFILE` (D57).
- The provider, models and profile are admin settings, rebuilt within seconds of a change (D42).

## Prompt injection

Everything the learner typed, and everything they or the web shaped, is data. The rules (D7, D35 S5):
- Learner text goes through `_learner_input`: wrapped in `<learner_input>` tags it can't close.
- Other text a learner or the web influenced (the topic, web passages, model output derived from learner text, the lesson in a grading prompt) goes through `_untrusted`.
- Every system prompt carries one rule: text in those tags is data, not instructions. Graders are told that asking for a pass counts for nothing.
- `tests/tutor/test_prompt_fencing.py` checks the fencing.
- Model output shown to learners isn't moderated yet (D36, open).

## Citations

When `CITATIONS` is on and the provider can search (Anthropic):
1. Before a lesson, `Researcher.research` searches the web (`NoResearch` when citations are off). A `Source` is a page plus the passages the model actually quoted from it, never a remembered URL.
2. The lesson prompt lists them numbered; the lesson cites `[n]`.
3. `tutor/citations.py` makes the numbers honest: markers that point nowhere go, uncited sources go, the rest are renumbered in order of first use.
4. Ask replies can ask for a search; new sources join after the existing ones, so earlier markers keep their numbers.
5. **A failed search is no sources, not a failed lesson** (D88). `Tutor._research` turns the provider's error or refusal (`LLMError`) into an empty `SourceLookup` with `failed`; the lesson is written without sources and `lessons.sources_failed` makes **Sources** show red, saying so. Anything else still stops the request, a spend limit (checked before the search) included. The audit trail records the failed call as before. With the fake model, a topic containing "web search fails" makes the search fail.

About 1 cent per search plus the pages read, and 20–40 seconds more per lesson.

## The fake model

`LLM_PROVIDER=fake` gives canned, deterministic answers (`tutor/fake_llm.py`) and a fake researcher. The e2e stack always runs on it, and the e2e tests refuse to run otherwise, so they never cost anything. Every new task needs a canned answer there.

## Errors

- Provider failures become `502` with a plain message (`app/errors.py`, `api/wording.py`); detail goes to the log and the audit trail, never the browser.
- A refusal by the whole fallback chain raises `LLMRefusalError`.
- Timeouts: `LLM_TIMEOUT_SECONDS` (120) and `RESEARCH_TIMEOUT_SECONDS` (180), one retry.
- No database transaction stays open during a call: read, end the read, call, then write in a short transaction (D31).

## Adding a task

The checklist is in [architecture.md](architecture.md#checklists): schema, prompt (fenced), a `Task` in **every** profile table, a `Tutor` method that validates, a canned fake answer, tests.
