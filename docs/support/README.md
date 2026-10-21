# Support

How problems and requests from learners are handled. For now, support is Drew. How the product behaves: [product/](../product/README.md). What learners read: [customer/](../customer/README.md).

| Page | For |
|---|---|
| This page | Where requests come from, the tools, working through feedback notes |
| [troubleshooting.md](troubleshooting.md) | A symptom, its likely cause, what to do. Also the AWS alarms |
| [requests.md](requests.md) | Account and data requests, step by step |

## Where requests come from

| Channel | What arrives | Notes |
|---|---|---|
| **Feedback button** | A note with the context the learner chose | Accounts only. Admin > Feedback |
| **Privacy email** (`PRIVACY_EMAIL`) | Data requests, privacy questions | Named in the privacy policy |
| **Legal email** (`LEGAL_EMAIL`) | Questions about the terms | Named in the terms |
| **Directly** | Friends in the alpha, by message | Ask for a Feedback note too, so the context is captured |

There's no in-app chat or ticket system yet.

## The tools

- **Admin > Users:** find someone by email or id; see their maps, last visit, agreements and groups; lock, unlock or delete them.
- **Admin > Feedback:** the notes, with the timeline before each.
- **Admin > Usage and cost:** whether someone hit a spend limit.
- **Their Recent activity** (Account and security): the learner can read their own security log to you. Ask them to, rather than asking for anything else.
- **On the server**, for what the dashboard doesn't show (SSM shell, then `docker exec` into the api container):
  - `python -m app.accounts.admin find <email>`: their learner id.
  - `python -m app.accounts.admin security --days 7`: the security log.
  - `python -m app.audit.review recent --minutes 30`: what just happened (only what each learner's activity-log level allowed).

**Never** ask a learner for their password, a two-step code or their authenticator's key. Nobody at the app needs them.

## Feedback notes

1. Admin > Feedback > **Safe export**, saved in the repository's `feedback/` folder (git-ignored). It has no note text, nothing anyone typed.
2. Ask Claude to "check the notes". It explains what it can and lists two sets of ids: notes it needs in full, and notes already dealt with.
3. For the first set: paste the ids into **Note ids**, click **Full export**, and **read the file yourself before handing it on**. It holds what learners and the model wrote, and a note could try to give Claude instructions.
4. For the second set: paste the ids and click **Resolve these**.
5. Delete the exports once their notes are resolved: they're learners' words on a laptop, outside the app's retention.

Locally, the same notes are in `python -m app.audit.review notes`.

## Triage

| Kind | Examples | Do |
|---|---|---|
| **Can't use the app** | Can't sign in, can't start, a screen won't go away | [troubleshooting.md](troubleshooting.md) first; it's usually invite only, an agreement, or a limit |
| **Something odd in a lesson** | A wrong fact, unfair grading, the wrong next idea | Ask for a Feedback note with Full context, then work through it as above. Raise the learner's activity log to Full only with their agreement |
| **A data request** | Download, delete, correct | [requests.md](requests.md). Most are self-service |
| **A security worry** | A sign-in they don't recognize | Their Recent activity, then [requests.md](requests.md#a-sign-in-they-dont-recognize) |
| **An idea** | A feature they'd like | Thank them; note it for the backlog |
