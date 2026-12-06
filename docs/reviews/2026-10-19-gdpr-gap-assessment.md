# GDPR gap assessment (2026-10-19)

> **Who ran it:** Claude (Claude Code, the agent that builds this app), at Drew's request, on code it had largely written itself. By reading the code, the Terraform and the providers' published terms. Not an independent assessment.

The app's processing of personal data checked against the EU GDPR, with the processor agreements it needs. It covers the code as of 2026-10-19 and `terraform/app`. **This isn't legal advice:** have a privacy lawyer review it before sign-ups open to the public.

Severity: **High** blocks serving EU users · **Medium** needed for compliance, not urgent while the app is invite only · **Low** good practice.

## 1. Does GDPR apply?

- The controller is Drew, an individual in the US with no EU establishment. GDPR still applies under Art. 3(2) when the app:
  - **(a)** offers its service to people in the EU. A public, English, free site that doesn't exclude the EU probably counts once sign-ups open.
  - **(b)** monitors their behaviour. The learner model, the learning gauge (answer latency, error trends: D26) and continuous placement (D24) profile how each learner performs over time, so this can apply **even to one invited EU friend**.
- The household exemption doesn't apply: it's a hosted service for others and a portfolio piece.
- The UK GDPR is almost identical; this assessment covers both.
- **Practical reading:** while the app is invite only with US friends, the exposure is small. Before inviting anyone in the EU or UK, or opening sign-ups, close the High gaps or block the EU (§6, option B).

## 2. What the app processes

| Data | Where | Whose | Kept |
|---|---|---|---|
| Email, OIDC subject, settings, admin/member flags, last seen | `learners`, Cognito | accounts | until the account is deleted |
| Password, TOTP secret | Cognito only (the app never sees them, D27) | accounts | Cognito |
| Anonymous cookie (SHA-256 only) | `learners` | anonymous | 90 days idle (D35) |
| Topic typed, maps, lessons, chat messages, answers, grades, misconceptions, placement conversations, parked questions | `curricula`, `lessons`, `assessments`, ... | all learners | until map/account deleted |
| Behavioural measures: latency to first keystroke, load, zone, scores | `study_events` | all learners | with the map |
| Model usage and cost per learner | `model_usage` | all learners | indefinitely (learner id nulled on deletion) |
| Security log: sign-ins with IPv6 /64 or IPv4 address and device, emails on account-created and invite events | `security_events` | accounts, invitees | 365 days, **not removed on deletion** |
| Activity log (Off by default; Anonymous or Full is the learner's choice) | `audit_events` | consenting learners | 14 days, **not removed on deletion** |
| Feedback notes and chosen context | `feedback` | accounts | until deleted by hand, **not removed on deletion** |
| Invitee emails | `invites` | people who haven't signed up | 14 days (D50) |
| Email links | `email_verifications` | accounts | until expiry |
| App logs (tracebacks may hold request data) | CloudWatch | all | 30 days (`log_retention_days`) |
| Disk snapshots (the whole database) | EBS | all | 7 days (`snapshot_days`) |
| Prompts with learner text, and web searches built from it | Anthropic (or OpenAI) | all | 30 days at the vendor (§5) |
| Feedback exports | Drew's laptop `feedback/`, read by Claude Code | accounts | until Drew deletes them (D49) |

**Special category data (Art. 9):** nothing asks for it, but free text can carry it. A topic like "living with type 1 diabetes", or a learner's question, can reveal health, religion or sexuality.

## 3. What's already strong

These belong in the Art. 30 record:

- **By design and default (Art. 25):** the activity log is off by default (D27); feedback context is the learner's choice (D29); Standard detail drops typed text (D35); the safe export holds nothing typed (D49).
- **Access and portability (Art. 15, 20):** Download my data, as machine-readable JSON (D52).
- **Erasure (Art. 17):** self-service account deletion, including the Cognito account (D45, D52); maps can be deleted on their own.
- **Storage limitation (Art. 5(1)(e)):** purges for the audit trail, the security log, idle anonymous learners and lapsed invites.
- **Security (Art. 32):**
  - Owner-scoped queries, tested across learners (D35).
  - No passwords in the app; MFA required for admin sessions (D48).
  - Encrypted disk and secrets (D42).
  - Origin closed to all but CloudFront (D41); Caddy's log drops addresses and tokens (D44).
  - CloudTrail, GuardDuty and alarms (D44).
- **No trackers:** no analytics, ad scripts, third-party fonts or CDNs. The anonymous cookie, the sign-in session in localStorage and the theme preference are all strictly necessary or asked for, so **no cookie banner is needed** under ePrivacy Art. 5(3). The privacy notice still has to describe them.
- **Rectification (Art. 16):** the email follows Cognito's on sign-in (`accounts/learners.py`).

## 4. Gaps

### High

**G1. No privacy notice (Art. 12–14).** There's no privacy page, and neither Cognito's sign-up page nor the invite email links to one. The notice needs:
- who the controller is, and a contact email;
- each purpose with its lawful basis (table below);
- recipients (AWS, Anthropic, OpenAI if used);
- the transfer to the US and its safeguard (DPF/SCCs);
- the retention table from §2;
- the rights, how to use them, and the right to complain to a supervisory authority;
- that grading and placement are automated (see G13);
- what's stored in the browser.

Link it from the start page, the footer, the Account page and the invite email (Art. 14 for invitees). Cognito's managed login can't show a link, so show the notice in the app at first sign-in (with G2).

| Purpose | Lawful basis (Art. 6) |
|---|---|
| Tutoring: maps, lessons, grading, learner model, gauge, placement | (b) contract |
| Account, sign-in, email proof, invites | (b) contract; invitees: (f) legitimate interest |
| Security log, rate limits, spend caps, abuse limits | (f) legitimate interest, or (c) legal obligation for security |
| Activity log at Anonymous or Full; feedback context | (a) consent (opt-in, off by default) |
| Model profile trials (D32), usage reports | (f) legitimate interest |

**G2. No terms of service or minimum age (Art. 8).** The app accepts anyone, and a tutor attracts students. Under 16 (13–16, varying by country), the consent basis needs a parent's consent.
- Set a minimum age: 16 is the simplest rule that works across the EU; 18 avoids the question entirely.
- State it in short terms of use, and ask for agreement at first sign-in. Store when it was accepted, and which version.

**G3. No record of processing activities (Art. 30).** The under-250-employees exemption doesn't apply, because the processing isn't occasional. §2 and §3 of this file, plus the lawful-basis table, are most of it. Keep it as `docs/privacy/ROPA.md`.

**G4. Processor agreements and transfers aren't on file (Art. 28, 44–46).** See §5. Each vendor's DPA probably exists by default, but nothing records that it was checked, which account it covers, or that the transfer has a safeguard.

**G5. Account deletion leaves personal data behind (Art. 17).** `removal.delete_account` deletes the learner row and its cascade, but not:
- `feedback` rows: note text, `learner_id`, and at Full the map and lesson context. No foreign key, so nothing cascades.
- `audit_events` with that `learner_id`: at Full, verbatim text for up to 14 days.
- `security_events` that hold the **email**: `account_created`, `invited`, `invite_accepted`, `invite_revoked`. They stay 365 days.

Fix:
- Delete `feedback` and `audit_events` by `learner_id` in `delete_account`.
- In the security log, store a keyed hash of an email rather than the address, or blank it on deletion. Keeping the `account_deleted` event itself (id only) is fine under legitimate interest.
- Test that a deleted account's id appears in no table.
- *Done 2026-10-20 (TECH_SPEC D69):* notes and activity log deleted; the email in the security log replaced, keeping the events.

### Medium

**G6. Lowering the activity-log setting keeps what was recorded (Art. 7(3)).** Withdrawing consent stops future recording (`learners.update_settings`). Full-detail rows recorded before it stay for up to 14 days.
- Either delete the learner's `audit_events` when the level drops, or say on the setting that existing records expire within 14 days.
- *Done 2026-10-20 (TECH_SPEC D69):* lowering the level deletes them, and the setting says so.

**G7. Sensitive data in free text (Art. 9).** There's no Art. 9 basis.
- Say in the notice and under the topic box: "Don't include personal details, such as health information, in topics or answers."
- Optional: a fast-model check on topics that flags obvious special-category topics before a map is made (it fits the `Moderator` interface, D36).
- *Done 2026-10-19 (TECH_SPEC D62):* the line under the topic box, and a check that asks before identifiers (emails, phone, card and ID numbers; names and addresses with the deep check) go to the model. It doesn't detect health information, so the notice line is still needed.

**G8. No breach procedure (Art. 33–34).** The alarms exist (D44), but nothing says what to do when one fires.
- Write `docs/INCIDENT.md`: who assesses; the 72-hour clock to the supervisory authority (through the Art. 27 representative, G10); when learners must be told; a breach log, kept even for breaches that aren't reported.
- Anthropic must notify Drew within 48 hours of a breach on its side (its DPA), which leaves about a day.

**G9. No legitimate-interest or DPIA screening on file (Art. 6(1)(f), 35).** A full DPIA is probably not mandatory: there's no large-scale profiling, and no decision with legal effect. But the app uses a new technology (LLMs) and profiles learning performance, which are two of the regulators' screening criteria.
- Write a one-page screening that concludes "no DPIA needed, because ...".
- Add short legitimate-interest balancing tests for the security log, the per-address limits and the model trials.

**G10. No EU or UK representative (Art. 27).** A non-EU controller under Art. 3(2) needs one, unless the processing is occasional and low risk. Continuous tutoring isn't occasional.
- Representative services cost roughly €100–€300 a year (EU and UK).
- The alternative is to keep EU and UK users out (§6, option B).

**G11. Claude Code reads learner data (Art. 28, 32).** Each of these sends learners' personal data to Anthropic, under whatever terms cover Drew's Claude Code account:
- the full feedback export (learners' words);
- `review note --full` on the local database, if it ever holds real learners' data;
- even the safe export, which is pseudonymous: ids and times are still personal data.

If that account is a consumer Pro or Max plan, the consumer terms apply, not the DPA: training is allowed if opted in, and data can be kept longer.
- Run Claude Code under a Commercial organization (an API key or Team/Enterprise), so the DPA covers it.
- Or, at minimum, confirm "Help improve Claude" is off, only send full exports when needed, and list this in the Art. 30 record as a processing purpose (debugging) with Anthropic as recipient.

### Low

**G12. Inactive accounts are kept forever (Art. 5(1)(e)).** Accounts are never purged.
- Consider: after 24 months unseen, email a warning, then delete 30 days later.
- `model_usage` keeps map ids and costs indefinitely. Once the learner id is nulled it's close to anonymous, but set a cap anyway (for example, 2 years).

**G13. Automated decisions (Art. 22).** Grading and placement are fully automated, but they only steer lessons. Nothing has a legal or similarly significant effect, so Art. 22 doesn't apply.
- Say so in the notice.
- Revisit if the app ever issues certificates, or reports results to employers or schools.

**G14. Anonymous learners can't download their data.** Their cookie identifies them, so Art. 15 still applies. They can delete maps, and idle ones are purged after 90 days.
- Simplest fix: let `/me/export` serve cookie learners too.

**G15. Deletion and backups.** Deleted data lives on in snapshots for 7 days and in Anthropic's logs for 30. That's acceptable if the notice says so, and a restore re-applies past deletions.
- Keep a list of deleted learner ids, applied after any restore. Only `account_deleted` events hold them, and those age out after 365 days, which is enough.

**G16. Data residency (optional).** Everything runs in us-east-1. It's lawful with SCCs/DPF, but EU-friendly options exist: an EU region for the stack, and Anthropic's `inference_geo` (data residency is ZDR- and HIPAA-eligible). Not required.

## 5. Third parties and the agreements each needs

| Party | Role | What reaches it | Agreement | Transfer safeguard | Action |
|---|---|---|---|---|---|
| **AWS** (EC2/EBS, CloudFront, S3, Cognito, SES, CloudWatch, SSM, Route 53) | Processor | everything | AWS GDPR DPA, part of the AWS Service Terms automatically | SCCs in the DPA; AWS is DPF-certified | Download the DPA from AWS Artifact; keep it with the Art. 30 record |
| **Anthropic** (Claude API, web search) | Processor | prompts holding learner text; search queries built from learners' questions | DPA incorporated into the Commercial Terms (effective 2025-02-24): no signing step, but **only if the API key belongs to a Console organization under the Commercial Terms** | SCCs Module 2/3 (Irish law) in the DPA, plus UK/Swiss addenda; reportedly DPF-certified | Confirm the organization type; save a copy of the DPA; subscribe to sub-processor notices (anthropic.com/subprocessors; 15 days to object); optionally request ZDR |
| **OpenAI** (only if production switches provider, D42) | Processor | the same as Anthropic | DPA **must be executed** (a form on OpenAI's site); it isn't automatic | SCCs in the DPA | Sign it before ever switching production to OpenAI. Today an admin can switch it in the dashboard, so make this a deploy-time rule, or sign now |
| **Ollama** | none | nothing leaves the machine | none | none | none |
| **Let's Encrypt**, **GitHub** | none, for learner data | certificates; code with no learner data (`feedback/` is git-ignored) | none | none | Keep `feedback/` and database dumps out of git |
| **Claude Code** (Drew's tool) | Processor, if under the Commercial Terms | feedback exports, local data | depends on the plan (G11) | as for Anthropic | See G11 |
| **Stripe** (future, D27) | Independent controller for card data | name, email, card | Stripe's DPA and terms | Stripe's SCCs | When payments are built |
| **EU/UK representative** | Art. 27 representative | contact requests | service contract | none | G10 |

**Vendor facts that belong in the notice** (checked 2026-10-19; recheck before publishing):
- **Anthropic:**
  - API inputs and outputs are deleted within 30 days by default, and kept up to 2 years if flagged for a usage-policy violation. They aren't used for training without permission.
  - Zero data retention is available on request. Web search is ZDR-eligible. Structured outputs (which the app uses) cache only the JSON schema, for up to 24 hours, and the app's schemas hold no personal data.
  - "Covered Models" (Fable 5.1, Mythos 5.1, Fable 5, Mythos 5) require 30-day retention and can't use ZDR. The app's defaults (Opus 5.5, Haiku 5.5) aren't covered models. Choosing one in the dashboard would rule out ZDR.
- **OpenAI:** abuse-monitoring logs are kept up to 30 days. ZDR and Modified Abuse Monitoring need approval. EU data residency is available for new API projects only.

## 6. Recommended order

**Option A: comply (before inviting anyone in the EU/UK, or opening sign-ups)**
1. Confirm and file the AWS and Anthropic DPAs; decide on OpenAI (G4, §5). *A manual step for Drew.*
2. Fix deletion (G5) and consent withdrawal (G6). Code, about a day with tests.
3. Privacy notice, terms with a minimum age, and agreement at first sign-in (G1, G2, G7).
4. Art. 30 record, screenings and breach runbook (G3, G8, G9). Documents only.
5. Claude Code account under the Commercial Terms (G11).
6. Appoint an EU/UK representative (G10).
7. Low items when convenient.

*Decided 2026-10-20 (TECH_SPEC D69): option B. The alpha doesn't target the EU or UK, but blocking them keeps the monitoring risk (Art. 3(2)(b)) at zero; items 2 and the G1/G2 terms are done anyway. Revisit before opening sign-ups or marketing abroad.*

**Option B: keep the EU and UK out for now.** Use CloudFront geo restriction for EU/EEA and UK countries, a note in the terms, and no invites to people there.
- Cheap, and reversible later.
- It doesn't help with travellers or VPN users, but it shows the service isn't offered there, which is what Art. 3(2)(a) turns on.
- Items 1, 2 and 5 are still worth doing: they're good practice, close to free, and US state privacy laws (such as CCPA's) ask for much of the same.

## Sources

- [Anthropic Data Processing Addendum](https://www.anthropic.com/legal/data-processing-addendum)
- [Anthropic: API and data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)
- [Anthropic: how long organization data is stored](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
- [OpenAI: your data (API)](https://developers.openai.com/api/docs/guides/your-data)
- [OpenAI: data residency in Europe](https://openai.com/index/introducing-data-residency-in-europe/)
- Secondary, not authoritative: [compound.law on Anthropic SCCs](https://compound.law/en-DE/tools/anthropic-scc/), [companyscope on Anthropic](https://companyscope.io/vendors/anthropic)
