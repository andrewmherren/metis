# Project Timeline

A documentary-style account of how this project evolved: the turning points, the reasoning, the dead ends. Not a log of every change. For the raw conversation that started it all, see [Inception.md](Inception.md).

---

## 2026-10-17: The idea, and the first decisions

**The problem.** Drew wanted to use Claude to learn new subjects (stock investing first) and kept hitting the same wall. The AI behaved like a subject-matter expert who'd forgotten what it was like not to know the subject. It started too high-level, then went far too deep when asked to dig in. What was missing was a *teacher*: someone who maps the territory, finds where you are, and walks you through it in order, the way you'd teach a child addition before subtraction before order of operations.

**Prompting first.** An earlier claude.ai chat concluded that a well-designed tutor prompt plus a "learner state" file gets most of the way there. A real harness, with a concept graph and mastery tracking enforced by code, was flagged as the next step if prompting drifted, and as a credible portfolio piece.

**From idea to project.** In the first Claude Code session, the harness idea took shape around one principle: *code decides what to teach next; the LLM only teaches and grades.* Delivery options were compared: an MCP server/skill, a Claude artifact, or a standalone web app. Along the way, a half-remembered "sign in with your AI account" billing feature turned out to be OpenAI's (Sign in with ChatGPT), while Anthropic had moved to block third-party use of Claude subscriptions.

**Goals clarified the answer.** Drew laid out four goals: a genuinely useful tool, a portfolio project, possibly making it available to others, and those others being mostly non-AI people. That last one settled it: a standalone web app, built in thin real slices rather than throwaway prototypes, with explicit gates to kill the idea cheaply if it doesn't beat the built-in study modes.

**Stack chosen.** FastAPI + React, hosted on AWS with Terraform (deferred until deployment), and all local development inside Docker to keep the host machine clean. Decisions are recorded in [TECH_SPEC.md](../TECH_SPEC.md).

**Guardrails before code.** Before any code existed, Drew set ground rules for working with AI agents. Agents can never read secrets: deny rules plus a project hook block secret files and environment dumps, layered on the user-level secrets hook already in place. Git stays local, with GitHub handled by hand. Manual setup tasks go into a checklist folder rather than long chat replies. Playwright MCP was passed over as too token-hungry, in favor of e2e tests in Docker plus Claude in Chrome for occasional visual checks.

**The skeleton and the engine.** A three-container dev stack (Postgres, FastAPI, React) came up first. The product name was kept out of the code entirely, read from configuration because it's still undecided. Then came the heart of the project: the curriculum engine, written as pure, deterministic Python with no LLM in sight. The tests caught a real design gap. When a learner failed a review of a foundational concept, the picker would still schedule reviews of material built on top of it. The fix became a rule worth stating: every pick, reviews included, requires its prerequisites to be mastered, so a cracked foundation is repaired before anything stacked on it.

**Teaching meets the model, and a blind spot surfaces.** The LLM layer was built as a single narrow interface, "prompt in, validated object out," with Claude behind it. It quickly grew a second connector for OpenAI-compatible servers, so development could run against Ollama on Drew's own GPU at no cost. While planning that, Drew named a deeper risk: a curriculum built purely from model memory goes stale, which is a real problem for fast-moving subjects. That became a planned research phase, with web research before a curriculum is drawn and a user-triggered "is this still current?" review. It also shaped the data model early: curricula would be versioned, so a learner's progress survives an update.

**A usable app.** Step 6 put a face on the engine: type a topic, review the map of the whole subject, approve it, then learn one idea at a time while a sidebar tracks mastery across the map. Tangent questions get a one-line answer and resurface inside the lesson that covers them. While Drew's local model was still downloading, development ran against a "fake" model of canned responses, which also made the end-to-end tests free and deterministic. Those tests exposed a tuning flaw in the mastery model. It was meant to need two strong answers, but realistic strong grades of about 0.9 actually needed three. The threshold was lowered to match the design's intent, a small example of the tests checking the design and not just the code.

**Next:** run the app against a real model (Ollama locally, then Claude) and start the Stage 1 gate: real use on stock investing.
