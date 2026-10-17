# Inception

The conversations that started this project, up to the point where project files were first created. Spelling has been cleaned up; content is otherwise as it happened.

**Date:** 2026-10-17

---

## Part 1: Prior chat on claude.ai (pasted into the first Claude Code session)

### Drew

One of the challenges I have with AI (Claude is my primary) is that I want to use it to learn about new topics (stock investing, for example), but I find it very challenging to learn from if I don't already know enough to guide it. It's like talking to an SME who has no memory of what it's like to not yet know the subject, so it tends to be a very poor teacher. It tends to start at too high of a level to be useful (which is a fine starting place), but then when I try to dig into a subject it goes into too much detail to make sense.

What I really want is for AI to act like a true teacher, where it can "give me the lay of the land" then have a conversation to gauge my understanding of the different subjects, filling in gaps and educating me in a logical order. An example would be when you teach a child math: you give a high-level explanation of what math is (without mentioning multivariable calculus or differential equations) and you start to teach them simple addition of single-digit numbers. When it's clear they understand that, you move on to subtraction (not skipping to geometry), and then you might return to addition to teach adding larger numbers. Once you have taught addition, subtraction, multiplication, and division, you might teach order of operations and start letting them know about things like geometry and calculus that are "on the horizon" as future things that learning order of operations and eventually calculus will lead to, and why they want to know it.

How can I better do this with AI assistants? Is this just prompting? Do I need to create a harness? Are there existing tools that fulfill this?

### Claude

Mostly it's prompting, plus a bit of lightweight scaffolding. You don't need a custom harness to get 80% of the value. Your diagnosis is right, too: the model defaults to "answer the question at expert depth" because that's what most prompts reward. You have to change the job it thinks it's doing.

**Why it fails**

- *It has no model of you.* A human tutor continuously updates a picture of what you know. The AI only has what you've typed, so you have to make it build that picture explicitly.
- *It's answer-oriented, not curriculum-oriented.* Your math example is a prerequisite graph walked in order with mastery checks. Nothing in a default chat does that.
- *It answers at the depth you ask at.* When you "dig in" on a topic, you're pulling it into the deep end without having the vocabulary, so it complies.

**What fixes it: a teacher-mode prompt that does four things**

1. Maps the territory first: a short overview of the field, a rough ordered curriculum, and "on the horizon" items with a one-line why-they-matter. No depth yet.
2. Diagnoses before teaching: asks 3–5 quick questions to place you, instead of assuming.
3. Teaches one concept at a time, then checks: a small chunk, then a question you must answer (not "does that make sense?"). Moves on only when you show you've got it; loops back if not.
4. Controls depth: won't introduce a concept until its prerequisites are checked off. Parks tangents in a "later" list instead of chasing them.

A starter prompt to paste as the first message of any learning chat:

> Act as a tutor, not an expert answering questions. I'm a beginner in [topic].
> 1. Give me a one-screen map of the field: the major areas, a suggested learning order, and what's "on the horizon" later and why it's worth reaching.
> 2. Ask me 3–5 short questions to find where I'm starting. Don't teach yet.
> 3. Then teach one small concept at a time (under ~150 words, one concrete example). End each with a question I have to answer in my own words.
> 4. Only advance when my answer shows understanding. If I'm shaky, re-explain differently. Revisit earlier concepts with harder variants (spaced review).
> 5. Never use a term I haven't been taught without defining it. If I ask a question that jumps ahead, give a one-line answer, add it to a "parking lot," and return to the path.
> 6. Every few concepts, summarize progress: mastered / shaky / coming next.

**Making it persistent (the "harness" question)**

- *Claude Project* with the prompt as custom instructions (equivalents: ChatGPT custom GPTs/Projects, Gemini Gems), so every chat starts in tutor mode.
- *A progress file:* end each session by producing a "learner state" note (mastered, shaky, parking lot, next topic) to paste into the next chat. The cheap version of a student model.
- *A Claude Skill:* worth it if you want `/teach <topic>` to behave consistently across projects.
- *A real harness:* a small app that stores a concept graph and mastery scores, picks the next concept, and generates quizzes. Worth building if you want it as a portfolio piece. LLM-driven knowledge tracing plus prerequisite graphs is the same shape as intelligent tutoring systems research.

**Existing tools:** Claude has a built-in Learning mode, ChatGPT has Study Mode, and Khanmigo targets K-12. Reasonable, but unverified for this use case; test one against the prompt on the same topic.

**Verdict:** start with the prompt plus the progress-file habit in a dedicated Project. If it still drifts after a few topics, that's the signal to build the harness.

---

## Part 2: First Claude Code session

### Drew

What would be your proposal for the real harness version of this project? Functionally, what would that look like to use? Would it be easy to integrate with the Claude Code desktop app or the VS Code Claude plugin? If not, would it be a webpage? I know there was a recent change where OpenAI (or maybe it was Anthropic) allows you to let users sign in to their account and use your app/tool against their account's billing, so if this had to be a webpage that could be an option. For now, just explore options and how this would compare to things that are already available.

### Claude

**Correction on billing:** that was OpenAI. "Sign in with ChatGPT" billing was announced at DevDay (Sept 29, 2026); users can let a third-party app draw from their Plus/Pro plan with per-app weekly caps. Anthropic went the other way: since Feb/Apr 2026, Claude subscription OAuth can't be used by third-party tools (API keys required). The one sanctioned way to run on someone's Claude plan is a Claude artifact, which can call Claude and keep a small database.

**What it would feel like to use**

1. "Teach me stock investing" → it builds a concept map (~30–60 concepts with prerequisite edges). You see the whole map, mostly greyed out, with "on the horizon" nodes showing what they unlock.
2. Placement: a 5-question diagnostic marks some concepts known.
3. Lesson loop: the harness picks the next concept whose prerequisites you've passed → short lesson → you answer a question in your own words → Claude grades against a rubric → mastery score updates. Shaky concepts get re-taught differently; mastered ones come back later as harder review.
4. Tangents go into a parking lot attached to the right future node.
5. Next session opens with review of decaying concepts, then continues.

**What makes it a harness rather than a prompt:** code decides *what* to teach next; the LLM only *teaches and grades*.

| Component | Job | LLM or code |
|---|---|---|
| Concept graph | Nodes, prerequisite edges, "why it matters" | LLM generates, you edit, then frozen |
| Learner model | Mastery per concept, last-seen, misconceptions | Code (simple knowledge tracing) |
| Next-concept picker | Unlocked + weakest + due-for-review | Code |
| Lesson/quiz generator | Explain using only mastered vocabulary | LLM, given the mastered-terms list |
| Grader | Score free-text answer against a rubric | LLM |
| Parking lot | Tangents attached to future nodes | Code stores, LLM answers in one line |

The vocabulary constraint is what fixes "too deep when I dig in."

**Delivery options**

- **A. MCP server + skill:** works in Claude Code (VS Code / desktop) and Claude Desktop chat; runs on the user's subscription; no visual map.
- **B. Claude artifact:** visual map, database, runs on the viewer's Claude plan; limited runtime, claude.ai only.
- **C. Standalone web app:** full control; billed via your API key or (OpenAI-only) Sign in with ChatGPT. Most work, best portfolio piece.

**Compared with existing tools:** Claude Learning mode and ChatGPT Study Mode handle per-exchange pedagogy but don't persist a prerequisite graph and mastery state for an arbitrary topic. Khanmigo does, but only for Khan's own curriculum. That gap is what this project would fill.

Sources: [The New Stack](https://thenewstack.io/sign-in-with-chatgpt/), [WorkOS](https://workos.com/blog/sign-in-with-chatgpt-plan-usage-scope), [eesel](https://www.eesel.ai/blog/sign-in-with-chatgpt), [GIGAZINE](https://gigazine.net/gsc_news/en/20260220-anthropic-third-party-block), [roboin](https://roboin.io/article/en/2026/04/04/claude-bans-third-party-tools-requires-api-keys/), [Tom's Guide](https://www.tomsguide.com/ai/i-tested-chatgpt-5-study-mode-vs-claude-learning-mode-with-7-prompts-heres-the-winner), [Glasp](https://glasp.ai/articles/ai-study-modes-compared).

### Drew

This is great, let me add a couple more details. I would like to move and test fast so I can find out if it's an idea worth working on, but also, using Claude to code means this could likely be generated very quickly, so we need to balance stepping-stone projects vs going all the way in from the start. My goals are:

1. I want a useful teaching project.
2. (Really a tie for 1.) I want a good portfolio project. I'm a software engineer with ten years as a tech lead.
3. If it ends up being valuable, I would like to make it available to others.
4. If I make it available to others, it would likely have value to people who aren't necessarily AI people, and if they are, they may only get as far as talking to ChatGPT or Claude. Installing skills or MCPs or using special features within those ecosystems is likely beyond their comfort level.

### Claude

Goals 3 and 4 rule out MCP/skills as the end state, so the end state is a **web app**. Make each stepping stone a **thinner slice of the final product**, not a different product. The part to design carefully from day one is the **engine** (concept graph, learner model, picker, grading); UI, auth and hosting are swappable.

**Stage 1: single-user local web app (~a weekend).** Topic → approve map → lesson/question/grade loop with a mastery sidebar. Own API key, no auth, LLM calls behind a provider interface. *Gate:* after 1–2 weeks on stock investing, compare against plain Claude Learning mode. If it isn't clearly better at depth control and continuity, stop cheaply.

**Stage 2: deployed, multi-user, 5–10 non-AI testers.** Hosting, login, Postgres, per-user usage cap. *Gate:* do they come back for a second session unprompted?

**Stage 3: portfolio polish and/or launch.** Evals (grader agreement with hand-graded answers, graph sanity, vocabulary adherence), public writeup, then a billing decision (free tier + paid, or Sign in with ChatGPT).

**Risks:** generated graphs can be wrong (user review + evals); a lenient grader can mark shaky answers as mastered (the core quality risk); weak moat versus improving study modes (matters for goal 3, barely for goal 2); investing content needs an "educational, not financial advice" disclaimer.

**Open decision:** stack: TypeScript (Next.js) + Postgres, or FastAPI + React.
