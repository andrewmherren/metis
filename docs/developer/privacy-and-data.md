# Privacy and records

What the app records about people, who decides, and how it goes away. Tables and retention: [data-model.md](data-model.md). The learner-facing promises are the legal texts in `backend/app/legal/texts/`; change those first when what's collected changes.

## The audit trail (D20, D27)

What the app did and why, for reconstructing odd behavior.
- **Each learner chooses the level** (account menu > Activity log): Off (default), Anonymous (decisions and scores, nothing typed: lengths instead; no learner, map or lesson ids, in the columns or in paths and summaries), Full (everything, prompts and output included). Outside a learner's request nothing is recorded.
- **Recorded:** model calls (`AuditedLLM`), engine decisions (the pick and what it was picked from), check results, learner actions, map generation, state-changing requests, and errors with tracebacks.
- **Context:** one `AuditContext` per request (`audit/context.py`) carries the request, learner, map and lesson ids into deep code and into background jobs.
- **Sinks:** `AuditSink` writes each event in its own transaction, so events survive a rollback; a failure to record never breaks the request.
- **Reading it:** `python -m app.audit.review notes | note <id> | recent | resolve` locally; in production, the Feedback tab's exports (D49).
- **Turning it down deletes** what it had recorded under the learner's id (D69 G6). Anonymous events carry none, so they stay until the 14-day purge.

## Feedback notes (D29, D40, D49)

Accounts send notes with the Feedback button and choose the context: None (the note and the page, with ids as `<id>`), Anonymous (the screen and a snapshot of their map with their words reduced to lengths), or Full (with ids, so the audit trail can be replayed). Notes are product data in `feedback`, not purged with the trail.

Exports for Claude come in two levels, because a note is text anyone with an account wrote:
- **Safe** (default): only what the app recorded, with concept keys as stand-ins (`k1`) and other text as lengths. Nothing in it can carry instructions.
- **Full:** by note id, read by Drew first. Each note is fenced in a tag with a random id no note can close.
- Neither holds emails.

## Browser error reports (D87)

The web app reports its own errors (`frontend/src/lib/errorReport.ts`, `ErrorBoundary`) to `POST /api/client-errors`.
- **Sent:** the kind (window error, unhandled promise, crash while drawing), the error's message and stack, the page's path and the build. Never page content or anything typed. At most 5 per page load, each distinct error once; browser extensions' errors are ignored.
- **Kept:** the API log line (kind, path with ids as `<id>`, build, browser name and major version), 30 days, which the `client-errors` alarm watches. Path and build are cut to letters, digits and `/._-`, so a report can't forge another alarm's phrase. The audit trail, at the learner's own level: off by default; message and stack only at Full. The API strips queries from pages and stack URLs, and drops reports past 10 a minute per address.
- The Privacy Policy says so (D85).

## Personal information in what learners send (D62)

Before a topic, answer, question, advisor message, placement answer or feedback note is used, the route calls `PersonalInfo.check` (`privacy/guard.py`).
- **Layer 1, patterns** (`privacy/scanners.py`, for everyone): emails, phone numbers, card numbers (Luhn), US SSNs, IBANs, public IP addresses, passwords, PINs and API keys. Every pattern has bounded repeats, so no input can make it backtrack for long (a test walks each pattern).
- **Layer 2, Amazon Comprehend** (AWS, the `personal_info_deep_check` flag, off by default): names, addresses and other ids. It fails open. Names that appear in the learner's own course are dropped, so a lesson on Newton isn't flagged.
- **The question:** the API answers `409 personal_info_found` with the kinds and a redacted copy. The browser asks once: Cancel, Send without it, or Send anyway, and resends with the answer. The choice (kinds and where, never the text) goes in the security log.
- It protects learners from accidents, not from themselves: a determined client can skip it.

## Terms and agreements (D67)

- Documents are Markdown files in `app/legal/texts/` with a header: `version` (the text's date) and `agree_from`. A typo fix bumps `version`; a material change bumps `agree_from` too, and everyone agrees again.
- `app/legal/documents.py` lists which need agreeing to (terms, privacy) and which are part of them (acceptable use, cookies and storage, sub-processors). Placeholders (`{{app_name}}`, the emails, the governing law) come from settings.
- Agreements are append-only rows with a hash of the text. The API's `get_member` gate refuses with `agreement_needed` until the current versions are agreed to.
- **Before changing what's collected or why:** update `privacy.md`, bump both dates, and say so in TECH_SPEC.

## Engagement analytics (D70)

- The browser sends a heartbeat each minute while the app is visible and focused and the learner did something in the last 5 minutes (`hooks/useActivityHeartbeat.ts`). Nothing about what they did.
- `analytics/activity.py` counts at most one minute per 45 seconds per learner per day (an atomic upsert), in `ANALYTICS_TIME_ZONE`.
- `analytics/engagement.py` (pure) turns the rows into DAU/WAU/MAU, growth accounting, retention, minutes with percentile bands, weekday patterns and activation. Admins are left out, and admins see only totals.
- No opt-out: first-party and aggregate; the privacy policy says so.

## What stays on the device

- **Drafts** (`lib/drafts.ts`): unsent text in a lesson, the Ask box, the advisor and the assessment. Kept in `localStorage` per lesson or course, forgotten when sent, after 3 days, and at sign-out (D66).
- **The map tab** each course was left on, and the theme before sign-in.
- **The sign-in** (oidc-client-ts, `localStorage`), matching the provider's own session (D27).

## A learner's rights

- **Download my data** (`accounts/export.py`): settings, maps with their lessons and progress, the advisor, notes sent, agreements, the security log, the audit trail their level allowed, model usage and minutes used. Rows go out column by column, so new columns are included without a code change; a new table must be added there. Left out: the cookie's hash, the issuer, other people's data.
- **Delete my account** (`accounts/removal.py`): the same removal an admin does. See [data-model.md](data-model.md#deleting).
- **Regions:** the EU, the EEA and the UK are blocked at CloudFront, since the app doesn't meet the GDPR yet (D69). Revisit before opening sign-ups beyond invites.
