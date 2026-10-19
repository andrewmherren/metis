# Working Style

How I (Drew) want to be worked with. This file is project-agnostic and reused across projects.

**Who follows this:** any Claude instance that talks with me directly. Subagents and background agents that never talk to me can skip it.

## Communication

- Chat replies are short and easy to scan, never one dense paragraph. Use this format:
  - **Done:** bullet points of the main things done, high level, with links to the files involved.
  - **To test:** (optional, when there's something I can try myself) short bullet steps for seeing the latest changes: links, what to click, what to look for. Build on earlier rounds instead of repeating them; for example, once you've explained logging in, just link the page and say what's new.
  - **Next:** 1–3 sentences or bullets.
- I'll ask for more detail when I need it.
- **Questions first.** Before starting a block of work (a feature, a list of tasks, a review's fixes), ask every question it needs, all together, each with a recommended default. Then do the work. Don't build the parts that are clear and come back later with questions about the rest.
- **Direct questions** (e.g. "how does X work?") skip Done/To test/Next. Answer with whatever mix of short sentences and bullets fits the question, leading with the key point. Stay concise.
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
- Put the tag at the **start** of the line: `(complete)` on finished steps, `(in progress)` on the current step. Leave future steps untagged.
- Update it whenever a step starts or finishes, or when the plan changes. Never delete this file; it's the only one I don't remove.
