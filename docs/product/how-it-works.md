# How it works

The learning loop, in plain words. Each step notes what the app decides and what the AI does.

```mermaid
flowchart LR
    T["Type a topic"] --> M["The map is drawn"]
    M --> R["Review the map,<br/>choose how to go"]
    R --> A["Brief assessment<br/>(optional)"]
    R --> L
    A --> L["A lesson"]
    L --> C["Questions on it"]
    C -->|"100%"| N["Next lesson"]
    C -->|"Move on anyway"| N
    N --> L
    N --> Q["A quick check<br/>every few lessons"]
    Q --> L
```

## 1. A topic becomes a map

The learner types what they want to learn, in a sentence or two (up to 300 characters). The AI draws a map of 15 to 40 ideas, from the basics to a solid intermediate level:
- a few foundations at the base, then a core trunk, then 3 to 6 named areas;
- each idea lists what it builds on, a short summary and why it matters;
- each idea is scored for how important it is and how directly it serves what the learner asked.

The map grows on screen as it's drawn. The app checks it: no idea can depend on itself, even indirectly. Then the learner reviews it, chooses how to pick a path ("one branch at a time" or "ask me at every fork"), and starts with a brief assessment or from the beginning. Or discards it.

## 2. Placing the learner (optional)

The brief assessment is a short conversation, up to 5 questions, that adapts to the answers. The AI reads how the learner talks about the subject rather than marking answers right or wrong. Ideas it judges known are marked "Skipped ahead", along with their foundations, and checked later. It also adjusts which ideas matter most to this learner.

After each idea learned, the app quietly does the same with the learner's recent answers, so the map keeps fitting them.

## 3. What comes next

**The app decides, by fixed rules, in this order:**
1. **The idea the learner chose**, if they clicked one. Before teaching it, the app may ask up to 4 quick questions about what it builds on, so the lesson starts at the right level. If they don't know something, the lesson covers enough of it, and links it.
2. **A check on a skipped idea**, every 3rd lesson, foundations first.
3. **A refresher** on something learned, every 4th lesson, or every 2nd when the learning load is up.
4. **A review that's due**, most overdue first.
5. **An idea being learned** but not finished.
6. **A new idea** whose foundations are covered. At a fork, the learner picks, with tags ("Most important next", "Shortest path to your goal", "Elective") and an optional "Suggest a path".

The map always shows **Up next**, and how many lessons remain to the learner's goal.

## 4. A lesson

The AI first searches the web for good sources, then writes a short lesson (about 150, 250 or 350 words at Easy, Medium, Hard; new maps start at Medium) with one example, using only terms the learner has met or that the lesson introduces. It cites its sources by number.

The lesson names 1 to 3 key points. The learner then answers one question per key point, in their own words:
- The AI grades the answer and may ask up to 2 follow-ups about what's missing.
- A point is covered once a round is graded well enough. Otherwise a fresh question on the same point follows.
- "Your understanding" fills as points are covered. At 100% the idea is learned; the learner chooses **More questions** or **Next lesson**.
- **Move on anyway** is always there. The idea is marked "Keep practicing" and comes back later.

At any time the learner can switch to **Ask a question**. Answers come in the lesson's context and don't count toward the grade. A question about a later idea gets a short answer and is saved for that lesson.

## 5. Coming back

- **Reviews** are spaced: a day after learning, then twice as long each time it's remembered, up to 60 days. A missed review marks the idea "Keep practicing".
- **Refreshers** are quick and never undo a pass: a tired miss isn't forgetting. A miss just brings the review forward.
- **Looking back:** clicking a learned idea opens its lesson as it was left, ready for questions, with "Quiz me on this".
- Quick checks can bring their idea's lesson back with **Review the lesson**.

## 6. The learning load

A gauge watches signs of diminishing returns: mistakes on ideas already mastered, slower starts to answers than usual, and time studied today. Green, yellow from 75%, red at 100%. Yellow mixes in refreshers sooner; red suggests a 10-minute break, or stopping for the day. It's advice only and never stops the learner.

## Who decides what

| | The app (fixed rules) | The AI |
|---|---|---|
| The map | Checks it's sound; keeps it | Draws it and scores ideas |
| What's next | Always | Never |
| Where the learner is with each idea | Always | Gives the grade it's based on |
| Lessons and questions | Says which idea, which point, what's been asked | Writes them |
| Placement | Applies it, never downgrading | Judges what's known |
| Sources | Keeps only what was really quoted, numbered honestly | Finds and quotes them |
