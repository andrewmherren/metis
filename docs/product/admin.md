# The admin dashboard

Account menu > **Admin dashboard** (`/admin`). Only for the Admin group, and only in a session that signed in with two-step sign-in (D48). Every change an admin makes goes to the security log, and on AWS an email alert goes out.

| Tab | For |
|---|---|
| **Feedback** | Notes from the Feedback button, one at a time, filtered by sender. Each shows the page, the context the sender chose, and the timeline before it. **Resolve** or **Reopen**. **Safe export** (for Claude: no text anyone typed), **Full export** (by note ids: read it first), **Resolve these** (paste ids) (D49) |
| **Invites** | Invite by email, optionally into groups. Open invites with "open until" or "expired", who sent each, **Send again** (renews 14 days), **Revoke** (D50, D51) |
| **Users** | Search by email or id; filter accounts, anonymous learners or admins; 50 a page. Each row: maps, last seen, which terms they've agreed to, groups (including Admin), which AI models teach them, whether the course advisor may search the web for them (D96), **Lock** / **Unlock**, **Delete**. A filter shows who hasn't agreed to the current terms (D45, D61, D70) |
| **Groups** | Make, rename and delete groups. Admin is built in and can't be renamed or deleted (D55) |
| **Features** | Each flag: off, everyone, or some groups (D56) |
| **Engagement** | How the app is used, in aggregate, with release markers (below) |
| **Usage and cost** | AI spend and calls by day, task, model and profile; the top learners by cost |
| **Settings** | Everything the running app does: access, limits, models, teaching, retention. **Save changes** applies within seconds; a setting changed here wins over the deployment's until reset (D38) |
| **Model keys** | Paste an Anthropic or OpenAI key. Stored encrypted, never shown again; the last four characters identify it (D42) |

## Rules that protect admins

- New admins need a proven email, then their own two-step sign-in before the tools open.
- The first admin (`ADMIN_EMAIL`) can't be removed from Admin, locked or deleted here, so there's always a way back in.
- An admin can leave Admin themselves, after a warning, since nobody else may be there to undo it.
- Nobody can lock themselves.
- Groups decide what people see, never whether they may use the app.

## Settings, by group

| Group | Settings |
|---|---|
| Access | Invite only; support email (shown to a locked account; empty: the deployment's `SUPPORT_EMAIL`, else `ADMIN_EMAIL`) |
| Limits | Maps per anonymous learner and per account; daily spend per anonymous learner and per account; the app's daily budget; all anonymous learners' daily budget; new anonymous learners per address; model requests at once; writes per minute per address |
| Models | Provider, smart model, fast model, default profile, reasoning effort (OpenAI-compatible), timeouts, retries |
| Teaching | Citations, continuous placement, verify every N lessons, early review every N lessons, follow-up questions, lesson questions (`key_points` or `moving_average`), prerequisite questions, daily study minutes |
| Retention | Audit trail, security log, idle anonymous learners (days) |

The model's host and anything that holds a secret are deployment settings, not here (D44).

## Reading Engagement

Who's counted: learners who have agreed to the terms, not admins. Days are in Central time. A week or day still in progress is marked; lost learners and some figures wait for their period to end.

| Chart | Answers | Reading it |
|---|---|---|
| Active learners | How many people use it a day, week, month (DAU, WAU, MAU) | Look at the trend across releases, not one day |
| Stickiness | DAU ÷ MAU: how many of a month's learners come on a given day | Higher means habit. Published benchmarks disagree; treat any as a rough guide |
| Gained and lost, week by week | New, retained, returning and lost learners; the quick ratio (gained ÷ lost) | Above 1 grows; well above 1 grows fast |
| Do they come back? | Of each week's new learners, how many are active 1, 2, 4 and 8 weeks later | The curve flattening is the sign of a product people keep |
| Minutes per active learner | The median day, with a band covering the middle 90% | Medians, because a few long days skew an average |
| Days of the week | When people learn | For timing releases and emails |
| New learners' first week, and lessons | Activation (a lesson finished in the first 7 days), and lessons per active learner | More minutes with fewer lessons may mean struggle, not success |

Admins see totals and trends only; there's no per-person activity view.
