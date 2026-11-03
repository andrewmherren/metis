# Accounts and access

Who's asking, what they may do, and how the app keeps it that way. Code: `app/accounts`, `app/api/deps.py`, `app/api/limits.py`.

## Who's asking: the principal

`get_principal` (`api/deps.py`) turns each request into a `Principal`, one of three:

| Kind | How it's known | May |
|---|---|---|
| **Visitor** | Nothing: no token, no cookie | Read the legal documents, agree to them (which makes them an anonymous learner) |
| **Anonymous learner** | An HttpOnly cookie (`__Host-learner` over HTTPS); only its SHA-256 is stored | Make 2 maps, learn. No feedback, no settings menu |
| **Account** | A bearer access token from the sign-in provider, checked against its signing keys (PyJWT): issuer, expiry, signature, client | 20 maps, settings, feedback, sharing, its own data |

The app never sees a password (D27). Sign-in, sign-up, password reset and two-step codes happen at the provider: Keycloak locally, Cognito on AWS. Both are presets of one `OidcIdentityProvider` (`accounts/identity.py`).

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as Sign-in provider
    participant API
    B->>P: sign in (PKCE, react-oidc-context)
    P-->>B: access token (5 minutes on Cognito, refresh tokens rotate)
    B->>API: POST /api/session (Bearer token, anonymous cookie if any)
    API->>API: verify the token, find or create the account
    API->>API: move the anonymous learner's maps, agreements and activity to it
    API-->>B: /api/me: who, settings, features, what to agree to
    Note over API: Cognito's access tokens carry no email:<br/>read from userinfo, remembered 10 minutes
```

## How long a sign-in lasts (D75)

- **The API** refuses a token whose `auth_time` is over 14 days old (`sign_in_expired`, `accounts/sessions.py`). Refreshed tokens keep the first `auth_time`, so this holds however the provider rotates refresh tokens.
- **The browser** (`frontend/src/hooks/useSignInLimits.ts`, rules in `lib/session.ts`):
  - Renews the token itself: on opening, on coming back to the front, before expiry, and when the API answers `sign_in_expired` with a token about to expire. One renewal at a time; a failure is retried once, in case another tab renewed first.
  - Ends the sign-in after 7 days unused (a last-used time in localStorage, shared by tabs) or 14 days since signing in: revokes the refresh token, removes the user, shows `SignedOutBanner`.
  - `account.tsx` makes the `UserManager` itself, with `automaticSilentRenew` off. Don't call the context's `signinSilent`: it sets `isLoading`, and the app renders nothing while loading.
- **Providers:** Cognito's refresh tokens last 14 days; the local realm has a 7-day idle and 14-day maximum session. A realm already imported keeps its old values: delete the `keycloak` volume, or change them in the admin console, to pick these up.

## The gates

Each route depends on the gate it needs. They build on each other:

```mermaid
flowchart LR
    GL["get_principal_even_if_locked<br/>who"] --> G0["get_principal<br/>not locked"]
    G0 --> G1["get_admitted<br/>invite only"]
    G1 --> G2["get_member<br/>agreed to the terms"]
    G2 --> G3["get_learner<br/>makes an anonymous learner<br/>if needed (5 a day per address)"]
    G0 --> GA["get_admin<br/>Admin group + two-step session"]
    G1 --> GG["get_agreeing_learner<br/>for POST /api/agreements"]
```

| Gate | Refuses with | Rule |
|---|---|---|
| `get_principal` | `account_locked` | Not locked by an admin (D61). An allowlist (D92): only the routes that take `PrincipalEvenIfLockedDep` skip it |
| `get_admitted` | `invite_only` | While invite only, only admins, let-in accounts (`admitted_at`) and proven emails with an open invite |
| `get_member` | `agreement_needed` | Every current document that needs agreeing to has been agreed to at its `agree_from` version (D67) |
| `get_learner` | `too_many_new_learners` | A visitor making something becomes an anonymous learner, after agreeing |
| `get_admin` | `admin_needs_mfa`, `admin_sign_in_again`, `admin_sign_in_old` | In the Admin group, two-step set up through the app, this session signed in after that (D48), and in the last 12 hours (D75) |

Use cases made with `_use_case` start from `get_member`, so a new endpoint is gated by default. Routes that stay open: the legal documents, agreeing, `/api/me`, the account's own data (download, delete), signing out, feedback (accounts only, D40).

**A locked account** (D92) gets only: `GET /api/me` (to show it's locked), `POST /api/session` (signing in), its terms agreements, its security log, downloading and deleting its data. Changing its password goes to Cognito directly. `/api/me` lists no features for it, so their screens don't show. `test_only_the_allowlist_skips_the_lock_check` lists these routes: a new route that skips the check fails it until it's added there on purpose.

## Owner scoping

Every lookup of a map, lesson or assessment goes through a `Repository` built for one owner (`learning/repository.py`), so the owner is in the query. Anyone else gets 404, never a hint that it exists. Background jobs say `ANY_OWNER` explicitly, and run as the map's owner. `tests/api/test_authorization.py` sends a second learner's requests with the first's ids to every route.

## Invites, admission and locking

- **Invite only** (`INVITE_ONLY`, an admin setting) decides who can **create** an account. An invite lapses after 14 days and is deleted on first use; the account is then let in (`admitted_at`) and joins the invite's groups (D50, D51, D61).
- **Cognito's sign-up page** can't be hidden, so a pre sign-up Lambda asks `POST /api/internal/sign-up-check` (a shared secret) whether an email may sign up. It fails closed (D45).
- **Proven emails:** the provider says `email_verified`, or the learner opens a link the app emails them (D38).
- **The first admin** is `ADMIN_EMAIL`, once its email is proven. It can't be demoted, locked or deleted from the app, so there's always a way back in.
- **Locking** stops an account using the app or the admin tools and signs it out everywhere at Cognito. It can still download or delete its data (D61).

## Groups and feature flags

- Groups are named sets of accounts (`accounts/groups.py`). The built-in Admin group *is* the admins (D55).
- A feature flag (`accounts/features.py`) is off, on for everyone signed in, or on for chosen groups. A flag nobody has set is on for admins only; the deep personal-info check starts off for everyone (D56).
- Flags come with `/api/me` (`features`), and the API checks them itself where the feature acts.
- Flags never gate admin tools.

| Flag | Gives |
|---|---|
| `dev_settings` | The Dev settings page: the graph's style (D57; models and web search are set by an admin, D96) |
| `invites` | Inviting people from the Account page, and invite emails when sharing a course with someone new (D56, D60) |
| `personal_info_deep_check` | Amazon Comprehend's check for names and addresses, on AWS (D62) |

## Two-step sign-in

Cognito's hosted pages can't enroll an authenticator, so the app does it with the learner's own token (`accounts/two_step.py`: associate, verify, set preference). Confirming stores `two_step_enrolled_at` and signs out everywhere, which ends every session from before. Admin tools then need a session that signed in after that (`auth_time` in the token), which means it used a code (D44, D48).

## Limits

| Limit | Where | Default |
|---|---|---|
| Maps | `accounts/plans.py` | Anonymous 2, account 20 |
| Spend per learner per day | `accounts/plans.py` (`PlanLimits`) | Anonymous $0.50, account $5 |
| The whole app per day | `accounts/plans.py` | $20; past it every model call is refused |
| All anonymous learners per day | `accounts/plans.py` | $5; accounts keep working |
| Model-calling requests at once | `one_model_request_at_a_time` | 1 per learner, released when the route returns |
| State-changing requests | `api/limits.py` | 30 a minute per address (IPv6 /64) |
| New anonymous learners | `get_learner` | 5 a day per address |
| Rejected tokens | `accounts/identity.py` | 10 a minute from an address turns its token requests away for a while |

All are admin settings. They're counted in each process's memory, which is fine with one API process (D41).

## The security log

`security_events` records sign-ins (with a rough device and the address the limits use), account changes, admin changes, limits reached, personal-info choices, and data moved or deleted. Never tokens or secrets. Learners see their own under Account and security > Recent activity, in plain words (D52). The API also logs `security event: <kind>`, which the AWS alarms watch.
