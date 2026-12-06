# Requests

Common requests, step by step. Reply from the address the request came to, and note what you did.

## Invite someone

1. Admin > Invites: their email, and any groups they should join. **Invite**.
2. They get an email with a link and sign up with that address. The invite lasts 14 days; **Send again** renews it.
3. If the email didn't arrive: [troubleshooting.md](troubleshooting.md#getting-in).

## Download their data

Self-service: Account and security > **Your data** > **Download my data**. It's a JSON file of everything held about the account. There's no admin export; if they can't sign in, fix that first.

## Delete their account

- **Self-service:** Account and security > Your data > **Delete my account…**, confirmed by typing their email.
- **For them** (they asked, from the account's email): Admin > Users > find them > **Delete** > confirm.
- Either way: their maps, progress, notes, activity and sign-in go at once; backups clear within 30 days. The security log keeps the events without their email.
- The first admin's account (`ADMIN_EMAIL`) can't be deleted this way.

## Correct their data

- **Email:** changed at the sign-in provider (on AWS, an admin can in the Cognito console). The app picks up the new one at their next sign-in, and it must be confirmed again.
- **Progress:** there's no editing. They can retake ideas, use **Move on anyway**, or delete and restart the course.
- **Anything else:** say what's held (their data download shows it) and what can be removed.

## Lock or unlock an account

For abuse or a suspected leaked password.
- Admin > Users > **Lock**. It signs them out everywhere and stops them using the app. They can still sign in to change their password, see their recent activity and the terms, and download or delete their data (D92). Everything else, invites and settings included, is refused.
- **Unlock** when it's resolved. Both show in their Recent activity.
- You can't lock yourself or the first admin.

## A sign-in they don't recognize

1. Ask them to look at Account and security > **Recent activity** (each sign-in shows a rough location and device).
2. If it's not them: they change their password (Account and security > Sign-in) and set up two-step sign-in.
3. If you think the account is being misused meanwhile, lock it (above), then unlock once the password's changed.

## They lost their authenticator

1. Confirm it's them (reply to the account's email).
2. In the AWS console: Cognito > the user pool > Users > the user: reset their MFA.
3. They sign in with their password and set up two-step again in the app. An admin must then sign out and back in with a code.

## Make someone an admin

1. They need an account with a confirmed email.
2. Admin > Users > their row > Groups: add **Admin**.
3. They set up two-step sign-in in the app, sign out, and sign back in with a code. Until then the tools stay closed to them.

## Turn a feature on for someone

1. Admin > Groups: make a group (e.g. "Beta testers") if there isn't one.
2. Admin > Users: add them to it.
3. Admin > Features: set the flag to "Some groups" and choose the group.

## Which AI models teach them

Admin > Users > their row > **AI models**: Default, mixed, smart or fast. For comparing quality or cost; it's in Usage and cost by profile.

## Let the course advisor search the web for them

Admin > Users > their row > **Web search**. The advisor then looks up facts it's unsure of and cites the pages; slower and dearer (D59, D96). Works whether or not they have Dev settings.

## After the user pool is rebuilt

Everyone signs up again with the same email. Then, for each, from the api container: `python -m app.accounts.relink <email>` (shows what it would do), then `--apply`. Their history moves to the new sign-in. [cloud/operations.md](../cloud/operations.md#backups-and-recovery)

## Privacy or legal questions

Answer from the documents (`/legal/privacy`, `/legal/terms`) and [product/policies.md](../product/policies.md). For anything they don't cover, or anything that sounds like a legal claim, don't improvise: say you'll come back to them, and get advice.
