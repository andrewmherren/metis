# Access, limits, data and terms

The rules the product runs by. The legal texts themselves are in the app at `/legal`; this page summarizes them and the settings behind them. When they disagree, the legal text is what learners agreed to: fix this page.

## Who may use it

- **Adults in the United States.** The agreement box says so; there are no accounts for children (a children's notice is drafted but not in force).
- **Not the EU, the EEA or the UK:** visitors from there are turned away before the app loads, since the app doesn't meet the GDPR yet (D69).
- **Invite only** (on in production): only invited emails can create an account. Accounts created while the app was open keep working when it's turned on (D61).
- **Locked accounts** can't use the app, but can still change their password, see their recent activity and the terms they agreed to, and download or delete their data. Nothing else, including features added later (D92).

## Limits

All are admin settings. A learner who reaches one is told in plain words.

| Limit | Default | Then |
|---|---|---|
| Maps without an account | 2 | Asked to create a free account |
| Maps with an account | 20 | Delete one to start another |
| AI spend per day, without an account | $0.50 | Try again tomorrow, or create an account |
| AI spend per day, with an account | $5 | Try again tomorrow |
| The whole app's AI spend per day | $20 | Every AI request is refused until tomorrow (UTC) |
| All anonymous learners together, per day | $5 | They're asked to create an account; accounts keep working |
| New anonymous learners per address per day | 5 | Try again tomorrow |
| Changes per minute per address | 30 | Wait a moment |
| Open invites per person (invites flag) | 10 | Withdraw one first |

There's no paid plan yet (D8).

## What's kept, and for how long

| What | Kept |
|---|---|
| The account, its maps, lessons and progress | Until the account is deleted |
| Feedback notes | Until resolved and deleted, or the account is deleted |
| The security log (sign-ins, account changes) | 365 days |
| The activity log (only at the level the learner chose; off by default) | 14 days |
| Minutes of use per day | 25 months |
| Anonymous learners and their maps | 90 days after last use |
| Unsent drafts (in the browser only) | 3 days, or until sign-out |
| A sign-in on a device | A week unused, or two weeks in all (admin tools: 12 hours) |
| Database backups | Nightly copies: 30 days, in a second US region, locked against early deletion. Disk snapshots: 7 days |
| Error reports from the browser (the error, page, browser and build; nothing typed) | 30 days |

## Privacy promises

- **What learners type goes to the AI provider** (Anthropic in production) to be answered. It's under Anthropic's standard commercial terms and data processing addendum: no training on it, deleted within 30 days (up to 2 years if flagged for a usage-policy violation). The privacy policy says so, and that there are no negotiated terms, so learners still shouldn't enter private information. Copies of the agreements as accepted are kept outside git, in `legal/service_agreements/`.
- **The app asks before sending** text that looks like an email, phone number, card number, ID number or password, and offers to send it without (D62).
- **The activity log is the learner's choice:** Off, Anonymous (decisions, nothing typed, no ids) or Full. Turning it down deletes what it recorded about them.
- **Engagement is counted in minutes only**, never what was done, and seen by admins only as totals (D70).
- **No advertising or tracking cookies.** The browser keeps the sign-in and when it was last used, the theme and unsent drafts.
- **Learners can download everything or delete their account** at any time, from Account and security.
- **Emails:** account and security emails always; news and offers only with a way to stop them, which must be built before the first one is sent.
- **Inviting or sharing shows your email** to the person you invite or share with; both forms say so. An admin's invite comes from the app, not the admin (D74).

## The legal documents

| Document | Path | Agreed to? |
|---|---|---|
| Terms of Service | `/legal/terms` | Yes |
| Privacy Policy | `/legal/privacy` | Yes |
| Acceptable Use | `/legal/acceptable-use` | Part of the terms |
| Cookies and local storage | `/legal/storage` | Part of the privacy policy |
| Sub-processors | `/legal/subprocessors` | Part of the privacy policy |

- They're with **Liminal Spark LLC**, a Tennessee company, under Tennessee law. Questions go to the legal and privacy emails the documents name.
- They're placeholders for the alpha, not yet reviewed by a lawyer.
- **When they change materially,** everyone is asked to agree again: a screen appears in place of the app, and what they were typing is kept. Minor fixes don't ask again.
- Each learner's agreements are kept, with the exact version, and shown under Account and security > Terms and privacy.
