# Working Style

How I (Drew) want to be worked with. This file is project-agnostic and reused across projects.

**Who follows this:** any Claude instance that talks with me directly. Subagents and background agents that never talk to me can skip it.

## Communication

- Chat replies: **one short paragraph max.** I'll ask for more when I need it.
- Don't repeat instructions in chat. Put them in a NextSteps file and link to it.
- Be concise in files too: bullets or numbered steps, not essays.

## NextSteps directory (manual tasks for me)

- Manual tasks go in `NextSteps/` at the project root. It's git-ignored.
- **One concise .md file per task**, written as numbered steps or bullets.
- Prefix file names with numbers (`01-…`) when order matters. Put tasks for a later phase in a subfolder (e.g. `NextSteps/Stage2/`); those aren't due until that phase starts.
- In chat, just say "created a step for X" and give a direct link.
- I delete each file when the task is done. **Before starting new work, check `NextSteps/`.** If a file that's due still exists and the new work depends on it, or I'm moving to a new phase, remind me that step isn't finished.

## Project view

- Maintain `NextSteps/project_view.md`: a high-level list of the whole project's steps in order, one line each.
- Tag the finished steps `(complete)` and the current step `(in progress)`. Leave future steps untagged.
- Update it whenever a step starts or finishes, or when the plan changes. Never delete this file; it's the only one I don't remove.
