# The engine: deciding what to teach

`backend/app/engine` is the core of the project: plain Python with no I/O, no model calls and no clock (callers pass `now`). Use cases in `app/learning` load rows, build these objects, ask them what to do, and save the result. Tests: `backend/tests/engine/`.

| Module | Holds | Decisions |
|---|---|---|
| `graph.py` | `ConceptGraph`: an immutable DAG of concepts. Rejects duplicate ids, self-loops, unknown prerequisites and cycles. Teaching order is a topological sort, ties broken by the author's order | D13 |
| `learner.py` | `LearnerModel`: each concept's standing, mastery, attempts and review memory; `MasteryPolicy` holds the numbers and the grade bands | D13, D17 |
| `memory.py` | `ReviewScheduler`: when a learned idea is due, and how likely it's still recalled. `FsrsScheduler` (default), `DoublingScheduler`; `GradeBands` turn scores into Again/Hard/Good/Easy | D73 |
| `reviews.py` | `ReviewDistribution`: which due reviews happen now. `BetweenLessons` (default) or `AllAtOnce`, each with a daily limit; chosen per course | D73 |
| `picker.py` | `pick_next_concept`: the next step, a choice for the learner, or `Rest`. `peek_after`: the same, as if the learner had just left a lesson (for "Up next") | D19, D25 |
| `policies.py` | Branch policies (`NamedBranchPolicy`, `EveryForkPolicy`), verification cadence, early-review cadence (`RetrievalPolicy`) | D17, D26, D73 |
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
    passed --> unproven: review missed
    passed --> passed: review passed (FSRS sets the next one)
```

- **Lesson mastery** is a moving average of grades (weight 0.6). Under `key_points` (the default) the lesson passes when every key point has a round graded 0.7 or more, and the average is raised to the 0.75 threshold so reviews carry on.
- **A single check** (verify, review, probe) passes at 0.7.
- **Reviews** are scheduled by FSRS (D73). Each answer is graded Again (under 0.7), Hard (under 0.8), Good (under 0.95) or Easy, and FSRS updates the idea's memory: the stronger the answer, the longer until it's due. A missed review marks it "Keep practicing", and the memory keeps the lapse, so passing again starts from a shorter gap.
- **An early review** (stored as `retrieval`, once D26's refresher) counts as a review, but a miss never changes the standing: a tired miss isn't forgetting. It lapses the memory, so the next review comes sooner.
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
    V -- no --> M{"distribution allows<br/>a review now?"}
    M -- yes --> D{"a review due?"}
    D -- yes --> DR["likeliest forgotten first"]
    D -- no --> R{"early review due<br/>(every 4th; 2nd off green)?"}
    R -- yes --> RR["the learned idea<br/>closest to due"]
    R -- no --> L
    M -- no --> L{"anything learning?"}
    L -- yes --> LR["weakest first"]
    L -- no --> N{"new ideas unlocked?"}
    N -- yes --> B["branch policy:<br/>pick one, or ask the learner"]
    N -- no --> A{"anything still<br/>skipped/unproven?"}
    A -- yes --> VR
    A -- no --> E(["rest: today's limit reached,<br/>or the next review is later"])
```

- **Focus:** the idea the learner clicked or chose at a fork. It's taught even if prerequisites are missing; the lesson gets the gaps and bridges them (D19).
- **Probes:** `FrontierProbe` asks about the nearest uncovered prerequisite, most advanced first, and goes deeper only past ones the learner doesn't know. At most 4 (`MAX_PROBES`). A known probe passes the idea and skips its ancestors; an unknown one is just a gap.
- **Review distribution** (per course, D73): *between lessons* (default) allows a review only after a lesson, unless there's no lesson to give; *all at once* allows them back to back. Both stop at the day's limit (3, 5 by default, 10 or none), counted in `PickerState.reviews_today` over a calendar day in the app's time zone. Early reviews count too, and come only when no review is due.
- **Cadences** (`lessons_since_verification`, `lessons_since_retrieval`) count lessons only, so quick checks never set each other off.
- **Branch policy:** `branch` (default) asks only when new material spans two or more named areas, then stays in the chosen one. `fork` asks whenever an idea unlocks two or more. Maps with fewer than two areas fall back to `fork` (D21).

## A session, start to finish

A session is a lesson (new or continue: teach, then check) or a quick check (probe, verify, review, early review: one question, no lesson). One may be open per map (a partial unique index).

```mermaid
sequenceDiagram
    participant L as Learner
    participant UC as Lessons / Path (app/learning)
    participant E as engine
    participant T as Tutor
    L->>UC: Next (or click an idea)
    UC->>E: pick_next_concept
    E-->>UC: NextStep(concept, reason), Choice or Rest
    UC->>T: write_lesson (or write_check_question)
    loop each round
        L->>UC: answer
        UC->>T: continue_check (grade, maybe follow up, at most 2)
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

Green below 75, yellow from 75, red at 100. It's advice only: off green, early reviews come every 2 lessons instead of 4; red suggests a break. `python -m app.learning.load_report` checks whether green really retains better.

## Changing the engine

- Keep it pure: pass `now`, take state in, return decisions. If a rule needs data, the use case loads it and passes it in.
- A new rule with alternatives: a `Protocol` and default implementation beside its peers, a factory, a setting ([architecture.md](architecture.md#checklists)).
- Test with a small hand-made graph and known answers (`tests/engine/`).
- Record the decision in TECH_SPEC, with the alternatives considered.
