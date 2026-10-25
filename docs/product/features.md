# Features

Every feature, who gets it and what controls it. "Admin setting" means Admin > Settings; "flag" means a feature flag in Admin > Features. D-numbers point to [TECH_SPEC.md](../../TECH_SPEC.md) for the reasoning.

## Who gets what

| | Visitor | Anonymous learner | Account | Admin |
|---|---|---|---|---|
| Read the terms and policies | ✓ | ✓ | ✓ | ✓ |
| Make maps and learn | after agreeing | 2 maps | 20 maps | 20 maps |
| Settings menu, My courses | | | ✓ | ✓ |
| Feedback button | | | ✓ | ✓ |
| Share a course | | | ✓ | ✓ |
| Account and security page, download or delete data | | | ✓ | ✓ |
| Dev settings, inviting people | | | by flag | by default |
| Admin dashboard | | | | ✓ (with two-step sign-in) |

An anonymous learner is someone using the app without an account; their maps live in that browser. Signing in moves them to the account. While the app is invite only (production today), only admins, invited people and accounts already let in can use it; there are no anonymous learners.

## Learning

| Feature | What it does | Controls | D |
|---|---|---|---|
| Map drawing | 15–40 ideas in areas, drawn as the learner watches | | D18 |
| Map review | See the whole map first; choose path mode; start, assess or discard | | D17 |
| Brief assessment | Up to 5 questions to place the learner | | D22 |
| Continuous placement | After each idea learned, the AI revises what's known and what matters | Admin setting (on) | D24 |
| Start anywhere | Click any idea to learn it; questions first on what it builds on, up to 4 | Admin setting (probes) | D19 |
| Path mode | One branch at a time, or ask at every fork | Per course | D17 |
| Suggest a path | At a fork: tags and one recommendation | | D24 |
| Lessons | Short explanation, example, new terms, 1–3 key points | | D21, D65 |
| Level | Easy, Medium (default), Hard, per course; an open lesson offers a rewrite | Per course | D28, D54 |
| Citations | Lessons written from web sources, cited by number. If the search fails, the lesson comes anyway and **Sources** shows red: "Couldn't look up sources this time." | Admin setting (on) | D33, D88 |
| Resources | Practice ideas and links: search links (default) or suggested pages | Per course | D23 |
| Check conversation | One question per key point, up to 2 follow-ups, the understanding meter | Admin settings (follow-ups, lesson questions) | D18, D65 |
| More questions or Next lesson | At 100%, the learner chooses | | D34 |
| Move on anyway | Leave before 100%; the idea is "Keep practicing" | | D21 |
| Ask a question | Questions during a lesson or a quick check, in context, not graded | | D21, D68 |
| Parked questions | A question about a later idea, saved for its lesson | | D16 |
| Verification | Skipped ideas checked every N lessons | Admin setting (3) | D17 |
| Reviews | A learned idea comes back as it starts to fade. FSRS sets each next review from how well the last went: strong answers wait longer | | D73 |
| Review spacing | Between lessons (default) or all at once, and at most 3, 5 (default), 10 or unlimited a day; the most-forgotten first. At the limit with nothing new, the course says when more come | Per course | D73 |
| Early reviews | With none due, a review of the idea closest to due every N lessons (every 2 when tiring). Counts as its review; a miss doesn't undo the pass | Admin setting (4) | D26, D73 |
| Review the lesson | A quick check can show its idea's lesson | | D68 |
| Looking back | A learned idea's lesson as left, with "Quiz me on this" | | D34 |
| Learning load | The gauge: green, yellow, red, with advice | Admin setting (daily minutes) | D26 |
| Course advisor | "Ask about this course": how ideas fit, what next, anything at the course's level | Web search for it: Dev settings | D59 |
| Map views | Outline (default) and Graph tabs; the graph's style | Graph style: Dev settings (Levels default) | D58, D63 |
| Phone layout | The conversation fills the screen; the map in a drawer | | D64, D68 |
| Drafts | Unsent text kept in the browser for 3 days, cleared at sign-out | | D66 |

## Courses and sharing

| Feature | What it does | Controls | D |
|---|---|---|---|
| My courses | Every course with progress, the idea it's on, lessons to the goal, last studied; continue or delete | Accounts | D39 |
| Sharing | Send a copy of a map by email. The recipient sees it under "Shared with you" and accepts or declines; either can change theirs | Accounts. An invite for someone without an account needs the invites flag | D60 |

## Accounts

| Feature | What it does | Controls | D |
|---|---|---|---|
| Sign-in | At the sign-in provider (Cognito's pages, in the app's style); the app never sees passwords | | D27, D46 |
| Staying signed in | Until a week unused on that device, or two weeks since signing in; a note says why. Admin tools need a sign-in from the last 12 hours | | D75 |
| Confirm email | Needed for invites and admin rights; a link from the app if the provider hasn't confirmed it | | D38 |
| Two-step sign-in | An authenticator app, set up in the app with a QR code. Required for admins | | D44, D48 |
| Settings menu | Theme, activity log level, My courses, maps used | | D34 |
| Account and security | Tabs: Sign-in (password, two-step), Recent activity, Invites, Terms and privacy, Your data | | D52, D68 |
| Activity log level | Off (default), Anonymous, Full: what the app may record for troubleshooting. Turning it down deletes the past | Per account | D27, D69 |
| Download my data | Everything held about the account, as a file | | D52 |
| Delete my account | Everything, including the sign-in; confirmed by typing the email | | D52 |
| Invite someone | Up to 10 open invites, from the Account page. The email names them by their address; an admin's invite comes from the app. Its **Join** button opens the sign-up form with the invited address filled in (signed in already: the start page) | Flag: invites | D56, D74 |
| Emails | Invites, shared courses and email confirmations share one design: the app's colors, the brain at the top, a button, and a plain-text version | | D74 |
| Invite someone | Up to 10 open invites, from the Account page. The email names them by their address; an admin's invite comes from the app | Flag: invites | D56, D74 |
| Emails | Invites, shared courses and email confirmations share one design: the app's colors, the brain at the top, a button, and a plain-text version. The sign-in service's code emails (confirming an email, resetting a password, a sign-in code) have it too, the code shown large | | D74, D89 |
| Feedback | A note with chosen context: None, Anonymous, Full | Accounts | D29, D40 |
| Personal-info check | Before sending, asks if text looks like an email, phone or card number and so on | Deep check (names, addresses): flag, off | D62 |
| Terms and agreeing | A box before the first map; a screen when the terms change | | D67 |
| Updating banner | During a deploy, requests wait and are resent; nothing typed is lost | | D66 |

## Feature flags

| Flag | Gives | Starts |
|---|---|---|
| Dev settings | The Dev settings page: graph style, which AI models teach them, web search for the advisor | Admins only |
| Sending invites | Invite from the Account page; invites when sharing with someone new | Admins only |
| Deep personal-info check | Amazon Comprehend's check for names and addresses (costs per use) | Off for everyone |

Each flag is off, on for everyone signed in, or on for chosen groups. A new flag starts on for admins only, so it can be tried first.
