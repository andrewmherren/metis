# Troubleshooting

Find the message or symptom, then the likely cause and what to do. The messages are the app's own words.

## Getting in

| Learner sees | Likely cause | Do |
|---|---|---|
| "We're invite only right now. Have an invite? Log in or create an account with the email it went to." | Not signed in, and the app is invite only | Invite them (Admin > Invites), then they create an account with that email |
| "We're invite only right now. Check back soon." (signed in) | Their account's email has no open invite | Check the email matches the invite exactly; invite it, or **Send again** if it expired (14 days) |
| "Confirm your email (account menu, top right) to use your invite." | The email isn't proven yet | Account menu > **Send me a link**, then open it |
| Cognito's sign-up page refuses them | Not invited, or the app couldn't answer the sign-up check (it refuses when unsure) | Invite them; if they are, check the API is up (`/api/health`) and the Lambda's log |
| No sign-up code email | SES is still in its sandbox, or Cognito's own sender hit 50 a day | Spam folder first. [First deployment step 14](../cloud/first-deployment.md#d-set-the-app-up-20-minutes) |
| "That link has expired or was already used." | An old or used verification link | Send a new one from the account menu |
| "Your sign-in has expired. Please sign in again." | The session ended | Sign in again |
| "You were signed out after a week away." / "...a sign-in lasts two weeks." | Working as intended (D75): a week unused on that device, or two weeks since signing in | Sign in again. It can't be made longer per person |
| "Your sign-in ended." | The token couldn't be renewed: signed out everywhere (two-step set up, an admin's sign-out), or the provider refused it | Sign in again; if it keeps happening on one device, check its date and time are right |
| "Your account is locked... email (support address)" | An admin locked it. The address is Settings > Access > Support email, else the deployment's `SUPPORT_EMAIL`, else `ADMIN_EMAIL` | Admin > Users > **Unlock**, if that's right ([requests.md](requests.md#lock-or-unlock-an-account)) |
| A plain CloudFront error page (403), before the app loads | They're in, or appear to be in, the EU, EEA or UK (D69), or on a VPN that is | It's intended. A US learner on a VPN can turn it off |
| "Already authenticated as a different user" (local only) | A leftover Keycloak session | Clear cookies for `localhost:8080` or use a private window |

## Terms

| Learner sees | Likely cause | Do |
|---|---|---|
| "Before you continue" or "We've updated our terms" in place of the app | Terms or privacy policy changed materially, or never agreed to | Tick the box and **Agree and continue**. What they'd typed is kept |
| "That document was just updated. Please read the new version." | The terms changed while they were reading | The box asks again with the new version |
| The Start button stays grey on the home page | The agreement box isn't ticked, or the topic is empty | Tick it ("I agree to the..., and I'm 18 or older and in the United States") |

## Limits

| Learner sees | Likely cause | Do |
|---|---|---|
| "You've made 2 maps without an account..." | The anonymous limit | Create a free account; their maps move into it |
| "You've reached the limit of 20 maps..." | The account limit | Delete one from My courses, or raise it (Admin > Settings > Limits) |
| "That's today's tutoring for your account. It resets at midnight (UTC)." | Their daily AI spend cap ($5) | Wait, or raise it in Settings. Check Admin > Usage and cost for why |
| "That's today's free tutoring without an account..." / "Lots of people are learning without an account today..." | An anonymous cap | Create an account |
| "The tutor is resting for the day." | The whole app's daily budget ($20) is used up | Everyone is affected. Check Usage and cost for a runaway, then raise the budget if it's real use |
| "Still working on your last request. One moment, then try again." | One AI request at a time per learner | Wait for the first to finish |
| "That's a lot of requests at once. Please slow down a little." | 30 changes a minute from one address | Wait a minute |
| "Too many new learners from your connection today." | 5 new anonymous learners from one address a day | Create an account |

## Learning

| Learner sees | Likely cause | Do |
|---|---|---|
| **Sources** is red: "Couldn't look up sources this time." | The web search for that lesson failed (the provider's error or refusal); the lesson was written without sources (D88) | Nothing to do for one. Many: `review recent` for failed `Research via` calls, and Anthropic's status page |
| "Something went wrong. ... Reloading usually fixes it." | The page crashed while drawing; it was reported (D87) | **Reload**. If it comes back, the `Client error:` lines in the API log say where |
| "This looks like personal information" | The check found something like an email, phone or card number | Choose: Cancel, send without it, or Send anyway. A false alarm (a number that's an answer) is fine to send |
| "Something went wrong drawing the map." / "Drawing the map was interrupted." | The AI failed, or a deploy cut it off | Discard and try again. Interrupted maps are redrawn by themselves after a deploy |
| "The AI declined to draw a map for this topic." | The provider refused the topic | Rephrase it |
| "The AI service failed. Please try again." | The provider's API errored or timed out | Try again. Many at once: check the provider's status page and the API log |
| "The service isn't set up correctly yet." | No model key, or a bad setting | Admin > Model keys and Settings |
| "Keep going until the tutor is confident, or move on anyway." | Next lesson before 100% | Answer more, or **Move on anyway** |
| "Choose More questions or Next lesson first." | At 100%, they typed an answer | Pick one of the two |
| "This changed in the meantime. Reload to see the latest." | Two tabs on the same lesson | Reload |
| A banner: the app is updating | A deploy (a minute or two) | Wait: requests are resent when it's back, and typed text stays |
| "...Check whether it went through; your text is still here if not." | The connection dropped mid-send | Look at the conversation; resend if it's not there |
| "Can't reach the app right now." | The API has been down more than 10 minutes | Check the server: [cloud/operations.md](../cloud/operations.md#looking-at-it) |
| "That's today's reviews done" or "All caught up" | The course's daily review limit is reached with nothing new to learn, or everything's learned and the next review is later (D73) | Expected. The learner can raise the limit or switch to "All at once" in ⚙ Settings on the map |
| Reviews feel too many, or too few | The course's review settings: between lessons or all at once, at most 3, 5, 10 or unlimited a day | ⚙ Settings on the map > Reviews. Spacing between reviews comes from FSRS and how well each went; it isn't adjustable |
| Lessons too easy or hard | The course's level | Settings (on the map) > Lesson depth; the open lesson offers a rewrite |
| A wrong fact, or grading that seems unfair | The AI | Ask for a Feedback note with Full context |
| The learning load is red | Mistakes on mastered ideas, slow starts, or a long day | It's advice. A break or sleep resets it |

## Admins

| Admin sees | Likely cause | Do |
|---|---|---|
| "Admin tools need two-step sign-in set up here..." | Two-step isn't set up through the app (or was set up before D48) | Account menu > Two-step sign-in > Set up, then sign out and back in with a code |
| "Admin tools need a sign-in that used your authenticator's code." | This session signed in before two-step was set up | Sign out and back in |
| "Admin tools need a sign-in from the last 12 hours." | Signed in over 12 hours ago (D75) | Sign out and back in |
| "This is the app's main admin account (ADMIN_EMAIL)..." | Trying to delete or demote the first admin | Change `ADMIN_EMAIL` (a repository secret) and deploy first |
| A saved model key shows as unreadable | `SECRETS_KEY` was rotated | Enter the key again |

## Alarms

Emails from AWS to `ALERT_EMAIL`. Definitions: [cloud/infrastructure.md](../cloud/infrastructure.md#alarms).

| Alarm | First check | Then |
|---|---|---|
| `admin-changes` | Was it you or another admin? The security log (`security --kind admin_settings_changed`, and the other `admin_*` kinds) | If not: lock the account that did it, rotate model keys, review Settings |
| `two-step-enabled` | Who set it up (security log) | Expected after a new admin joins |
| `two-step-changes` without `two-step-enabled` | An authenticator changed outside the app | Treat as a stolen token: lock the account, sign it out, have them set up two-step again |
| `iam-principals` | CloudTrail: who created the role, user or key | A deploy creating something new is normal; anything else, delete it and rotate the deploy role's trust |
| `backup-missed` | `/teacher/backup` logs (ECS > the cluster > stopped tasks for the backup's reason). Right after the first deploy it's expected | Fix it, then run a backup now ([operations.md](../cloud/operations.md#backups-and-recovery)); the alarm emails OK |
| `unhandled-errors` | `/teacher/api` logs around the time | Fix forward; a learner may need telling |
| `client-errors` | `/teacher/api` logs: the `Client error:` lines (kind, page, build, browser; the message is in the activity log of a learner who allows it). One page or one build? | A new build: fix forward or redeploy the last good commit. One browser: check it's one we expect to work |
| Root sign-in | Was it you? | If not: the root password and MFA, now |
| GuardDuty | The finding in the console | Follow its guidance; isolate the server if compromised |
| Image scan | The CVE and package: ECR > the repository > the image's findings. A Python package (has a fixed version)? An OS package Debian hasn't fixed yet (no fixed version)? | Python: bump it in `uv.lock`, or, if it isn't the app's, find what brings it in (pip's vendored copies did, D94). Debian, fixed: the next deploy picks it up (images upgrade OS packages at build). Debian, not fixed yet: nothing to do; the next deploy after Debian ships one takes it (D94) |
| Budget | AWS Billing | Look for something unexpected running |
