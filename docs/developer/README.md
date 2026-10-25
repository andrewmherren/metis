# Developer docs

How the code works, for the agents and people who change it. *Why* each choice was made is in [TECH_SPEC.md](../../TECH_SPEC.md), cited here as D-numbers.

**The one rule:** code decides what to teach next; the model only teaches and grades.

| Page | Read it for |
|---|---|
| [setup.md](setup.md) | Running the app locally, settings, day-to-day commands, checks |
| [architecture.md](architecture.md) | The layers, one request end to end, checklists for common changes, a glossary |
| [engine.md](engine.md) | The core: standings, the picker, sessions, the learning gauge |
| [model-calls.md](model-calls.md) | The tutor, providers, model profiles, prompt fencing, citations, cost |
| [data-model.md](data-model.md) | Every table, retention, what deleting removes |
| [accounts-and-access.md](accounts-and-access.md) | Who's asking, the access gates, invites, admins, flags, limits |
| [privacy-and-data.md](privacy-and-data.md) | The audit trail, feedback, the personal-info check, agreements, analytics |
| [frontend.md](frontend.md) | The React app: layout, routes, the request pipeline, the course page |
| [testing.md](testing.md) | What each suite covers, and the rules for tests |
| [code-review.md](code-review.md) | A route through the whole codebase for a full review, with what's known |

Elsewhere: [cloud/](../cloud/README.md) for AWS, [product/](../product/README.md) for what the app does, [e2e/README.md](../../e2e/README.md) for the browser tests.

## For agents

- Start at [architecture.md](architecture.md), then the page for the area you're changing.
- Each page names the files; read them before changing them. Code comments cite D-numbers.
- When a change makes a page wrong, fix the page in the same branch ([.claude/rules/project.md](../../.claude/rules/project.md#documentation)).
