# The engine: deciding what to teach

`backend/app/engine` is the core of the project: plain Python with no I/O, no model calls and no clock (callers pass `now`). Use cases in `app/learning` load rows, build these objects, ask them what to do, and save the result. Tests: `backend/tests/engine/`.

| Module | Holds | Decisions |
|---|---|---|
| `graph.py` | `ConceptGraph`: an immutable DAG of concepts. Rejects duplicate ids, self-loops, unknown prerequisites and cycles. Teaching order is a topological sort, ties broken by the author's order | D13 |
| `learner.py` | `LearnerModel`: each concept's standing, mastery, attempts and review schedule; `MasteryPolicy` holds the numbers | D13, D17 |
| `picker.py` | `pick_next_concept`: the next step, or a choice for the learner. `peek_after`: the same, as if the learner had just left a lesson (for "Up next") | D19, D25 |
| `policies.py` | Branch policies (`NamedBranchPolicy`, `EveryForkPolicy`), verification cadence, retrieval policy | D17, D26 |
| `probing.py` | `FrontierProbe`: which prerequisites to ask about before teaching a chosen idea; `gaps` | D19 |
| `session.py` | `SessionPolicy`: follow-up limits, grading a round, confidence, when Next lesson and Move on are open | D31, D34 |
| `checks.py` | `CheckPolicy`: how many questions a lesson asks and when it's passed (`key_points`, `moving_average`) | D65 |
| `placement.py` | `place`: mark judged-known ideas and their foundations skipped, never downgrading | D22 |
| `priority.py` | `WeightedPriority` (60% importance, 40% goal relevance, times the learner's adjustment), route tags, "Suggest a path", lessons to the goal | D24, D25 |
| `load.py` | `SignalLoadGauge`: the learning gauge's zone from recent answers | D26 |

Every rule with a plausible alternative is a `Protocol` with a factory, chosen from settings in `app/learning/policies.py`.

## Standings

What the learner is with each idea. `passed`, `skipped` and `unproven` all **clear** it: what builds on it unlocks. The UI shows `unproven` as "Keep practicing" and never says "failed" (D17).

```mermaid
stateDiagram-v2
    [*] --> new
    new --> learning: lesson answer, not passed yet
    learning --> passed: lesson passed (CheckPolicy)
    new --> skipped: placement, a probe, or passing something built on it
    learning --> skipped: placement
    skipped --> passed: verify check passed, or a lesson built on it passed (confirm)
    new --> unproven: Move on anyway
    learning --> unproven: Move on anyway
    skipped --> unproven: verify check missed
    unproven --> passed: verify check or lesson passed
    passed --> unproven: spaced review missed
    passed --> passed: review passed (interval doubles, max 60 days)
```

- **Lesson mastery** is a moving average of grades (weight 0.6). Under `key_points` (the default) the lesson passes when every key point has a round graded 0.7 or more, and the average is raised to the 0.75 threshold so reviews carry on.
- **A single check** (verify, review, probe) passes at 0.7.
- **A retrieval check** (a refresher) never changes the standing. A miss only brings the next review forward: a tired miss isn't forgetting (D26).
- **Placement never downgrades** a cleared idea.

## Picking the next step

`pick_next_concept` tries each rule in turn and takes the first that gives an answer. The same state always gives the same pick: ties fall back to teaching order.

```mermaid
flowchart TD
    S([pick]) --> F{"focus set<br/>and not passed?"}
    F -- yes --> P{"a prerequisite<br/>to probe?"}
    P -- yes --> PR["probe it"]
    P -- no --> FT["teach the focus<br/>(gaps bridged)"]
    F -- no --> V{"verification due<br/>(every 3rd lesson)?"}
    V -- "yes, and something skipped/unproven" --> VR["verify it, foundations first"]
    V -- no --> R{"retrieval due<br/>(every 4th; 2nd off green)?"}
    R -- yes --> RR["refresher on the passed idea<br/>closest to its review"]
    R -- no --> D{"a review due?"}
    D -- yes --> DR["most overdue first"]
    D -- no --> L{"anything learning?"}
    L -- yes --> LR["weakest first"]
    L -- no --> N{"new ideas unlocked?"}
    N -- yes --> B["branch policy:<br/>pick one, or ask the learner"]
    N -- no --> A{"anything still<br/>skipped/unproven?"}
    A -- yes --> VR
    A -- no --> E([nothing left])
```

- **Focus:** the idea the learner clicked or chose at a fork. It's taught even if prerequisites are missing; the lesson gets the gaps and bridges them (D19).
- **Probes:** `FrontierProbe` asks about the nearest uncovered prerequisite, most advanced first, and goes deeper only past ones the learner doesn't know. At most 4 (`MAX_PROBES`). A known probe passes the idea and skips its ancestors; an unknown one is just a gap.
- **Branch policy:** `branch` (default) asks only when new material spans two or more named areas, then stays in the chosen one. `fork` asks whenever an idea unlocks two or more. Maps with fewer than two areas fall back to `fork` (D21).

## A session, start to finish

A session is a lesson (new or continue: teach, then check) or a quick check (probe, verify, review, retrieval: one question, no lesson). One may be open per map (a partial unique index).

```mermaid
sequenceDiagram
    participant L as Learner
    participant UC as Lessons / Path (app/learning)
    participant E as engine
    participant T as Tutor
    L->>UC: Next (or click an idea)
    UC->>E: pick_next_concept
    E-->>UC: NextStep(concept, reason) or Choice
    UC->>T: write_lesson (or write_check_question)
    loop each round
        L->>UC: answer
        UC->>T: continue_check (grade, maybe follow up; at most 2)
        UC->>E: SessionPolicy.grade_round, CheckPolicy
        E-->>UC: standing, confidence, next key point, passed?
    end
    Note over UC: passed: "More questions" or "Next lesson" (D34)
    L->>UC: Next lesson / Move on anyway
    UC->>E: move_on (if not passed), pick again
    UC-->>UC: background: reassess placement (D24)
```

Asking a question (Ask mode) goes to `Tutor.discuss` and is never graded. A question about another idea is answered briefly and parked for that idea's lesson (`parked_questions`).

## The learning gauge

`SignalLoadGauge` reads the last few answers across all of a learner's maps (`study_events`):
- **Primary:** errors on ideas already mastered, against the learner's own baseline (needs 3 such answers).
- **Secondary:** time to start answering drifting slower or erratic (alone it can reach yellow, never red).
- **Daily reserve:** active minutes against 180; a 6-hour gap (sleep) refills it.

Green below 75, yellow from 75, red at 100. It's advice only: yellow brings refreshers sooner, red suggests a break. `python -m app.learning.load_report` checks whether green really retains better.

## Changing the engine

- Keep it pure: pass `now`, take state in, return decisions. If a rule needs data, the use case loads it and passes it in.
- A new rule with alternatives: a `Protocol` and default implementation beside its peers, a factory, a setting ([architecture.md](architecture.md#checklists)).
- Test with a small hand-made graph and known answers (`tests/engine/`).
- Record the decision in TECH_SPEC, with the alternatives considered.
