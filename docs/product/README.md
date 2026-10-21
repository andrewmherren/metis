# Product

What the app is and how it behaves, for the product team and support. No code here: for that, see [developer/](../developer/README.md). The app's name comes from a setting (`APP_NAME`), so these pages say "the app".

| Page | What's in it |
|---|---|
| This page | What it is, who it's for, where it stands |
| [how-it-works.md](how-it-works.md) | The learning loop, from a topic to reviews, in plain words |
| [features.md](features.md) | Every feature: what it does, who gets it, what controls it |
| [admin.md](admin.md) | The admin dashboard, tab by tab |
| [policies.md](policies.md) | Access, limits, data, privacy and legal terms |

## What it is

An AI tutor that teaches any topic the way a good teacher would. A learner types what they want to learn. The app:
1. **Maps the subject:** a map of 15–40 ideas, foundations first, branching into areas.
2. **Places them:** an optional short conversation, so they don't start with what they know.
3. **Teaches one idea at a time**, in an order where each idea's foundations come first.
4. **Checks understanding** in a conversation, not a quiz: a question, follow-ups, a grade.
5. **Brings ideas back** for review before they're forgotten.
6. **Answers questions** along the way, and saves ones that jump ahead for the lesson that covers them.

Lessons cite the web pages they were written from.

## What makes it different

- **The app, not the AI, decides what comes next.** The order of ideas, what's learned and what's due are kept by the app and follow fixed rules. The AI writes lessons and grades answers. So it doesn't drift, skip foundations, or lose track between sessions the way a plain chat does.
- **Depth control:** lessons use only words the learner has met, and each map has a level (Easy, Medium, Hard).
- **The learner stays in charge:** they can start anywhere, move on when they like, and see why each lesson comes next.

## Who it's for

People who aren't AI experts: nothing to install or set up, plain words throughout. Open the site, type a topic, learn.

## Where it stands

- **Alpha:** free, invite only, for Drew and a few friends in the United States. 18 and over.
- It runs on one small server on AWS (about $24 a month, plus the AI's use).
- It's a side project of Liminal Spark LLC, not yet a product for sale.
- Visitors from the EU, the EEA and the UK are turned away for now.

Planned next stages: [TECH_SPEC.md §3](../../TECH_SPEC.md#3-staged-plan).

## Words we use

| Word | Means |
|---|---|
| **Course** or **map** | One topic's ideas and how they connect. "Course" in menus, "map" for the picture |
| **Idea** | One concept on the map. Each has a short summary and why it matters |
| **Area** | A branch of the map, such as "Taxes" in a course on investing |
| **Lesson** | A short explanation of one idea with an example, then questions on it |
| **Quick check** | One question with no lesson: a review, a check on a skipped idea, or a question before a lesson |
| **Review** | A question on something already learned, as it starts to fade. The better it's remembered, the longer until the next. Sometimes one comes a little early, between due ones |
| **Learned / Skipped ahead / Keep practicing** | Where the learner is with an idea. "Skipped ahead" means they showed they know something harder, so this one's assumed. "Keep practicing" means they moved on before mastering it |
| **Your understanding** | The meter in a lesson: 100% means the idea is learned |
| **Learning load** | A gauge of how close the learner is to diminishing returns today |
| **Brief assessment** | The placement conversation |
| **Course advisor** | A chat about the course as a whole ("Ask about this course") |
