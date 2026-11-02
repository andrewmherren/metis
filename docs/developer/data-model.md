# Data model

Every table is in `backend/app/models.py`; migrations are in `backend/migrations/versions/`. Rows never leave `app/learning` or `app/accounts`: use cases turn them into plain views first (`learning/views.py`).

## Learning

```mermaid
erDiagram
    learners ||--o{ curricula : owns
    curricula ||--|{ concepts : has
    curricula ||--o{ concept_states : "learner's standing per concept"
    curricula ||--o{ lessons : sessions
    curricula ||--o{ parked_questions : "asked ahead"
    curricula ||--o{ assessments : placement
    curricula ||--o{ study_events : "one per message"
    curricula ||--o{ advisor_messages : "course advisor"
    learners ||--o{ course_shares : "shares sent"
```

| Table | One row per | Notes |
|---|---|---|
| `curricula` | map | `status`: generating → draft → active, or failed. Holds the path state: focus, probe results, branch mode, level (`complexity`), resource-link source, and how reviews are spread (`review_mode`, `review_limit`: null for no limit, D73). `generation_heartbeat_at` lets a restart find interrupted maps (D66) |
| `concepts` | idea in a map | Keyed by `(curriculum_id, key)`; `key` is stable so progress could survive a new map version (D15). `prerequisites` is a JSON list of keys. `importance` and `goal_relevance` from generation (D24) |
| `concept_states` | idea the learner has touched | `engine.ConceptState`: standing, mastery, attempts, priority adjustment, and the review memory (`engine.Memory`: `next_review`, `last_review`, `review_stability`, `review_difficulty`, all null until it's first learned, D73) |
| `lessons` | session (lesson or quick check) | `reason` says which. The whole conversation is `messages` (JSON), with `version` for optimistic locking (D31). `check_progress` holds key points and graded rounds (D65); `sources` the citations (D33). At most one open per map (partial unique index) |
| `parked_questions` | out-of-order question | Released into the lesson for its idea |
| `assessments` | placement conversation | At most one open per map |
| `study_events` | learner message | For the learning gauge (D26): kind, score, latency, the zone at the time |
| `advisor_messages` | advisor turn | Kept with the course; part of the data download (D59) |
| `course_shares` | offer to share a map | A snapshot of the map (ideas, links, title), so the sharer can delete theirs (D60) |

There's one learner per map, so `concept_states` and `lessons` hang off the map, not the learner.

## Accounts and access

| Table | Holds |
|---|---|
| `learners` | Anonymous learners (a cookie's SHA-256) and accounts (OIDC issuer and subject, email, whether it's proven). `admitted_at` (D61), `locked_at`, `two_step_enrolled_at` (D48), own model profile, `advisor_search` (D96), Dev settings, `settings` (theme, activity-log level). `merged_into`: an anonymous learner who later signed in |
| `groups`, `group_members` | Named sets of accounts. The Admin group has a fixed id (`ADMIN_GROUP`); being in it is being an admin (D55) |
| `feature_flags`, `feature_flag_groups` | A flag's mode and groups. No row: on for admins only (D56) |
| `invites`, `invite_groups` | Open invites by email (lower case), and the groups the person joins (D51) |
| `email_verifications` | Single-use links proving an email; only the token's hash (D38) |
| `agreements` | Append-only: learner, document, version, hash of the text, when, first use or update (D67) |

## The app itself

| Table | Holds |
|---|---|
| `app_settings` | Settings an admin changed from their `.env` value (`app/runtime.py`, D38) |
| `app_secrets` | Model keys entered in the dashboard, encrypted under `SECRETS_KEY` (`app/vault.py`, D42), with their last four characters |
| `releases` | When each build first started, for the engagement charts (D70) |

## Records about use

| Table | Holds | Kept |
|---|---|---|
| `audit_events` | What the app did and why, at each learner's own level (D20, D27) | `AUDIT_RETENTION_DAYS` (14) |
| `security_events` | Sign-ins, rejected tokens, admin changes, data deleted or moved (D27). Never tokens or secrets | `SECURITY_RETENTION_DAYS` (365) |
| `model_usage` | Each model call and search: tokens, cost, task, model, profile. `learner_id` is set null on deletion, so spend totals survive | Not purged |
| `activity_days` | Minutes of active use per learner per day (D70) | `ACTIVITY_RETENTION_DAYS` (760) |
| `feedback` | Notes sent with the Feedback button, and the context the sender chose (D29) | Until the account is deleted |

Purges run at startup and every 6 hours (`app/main.py`). Idle anonymous learners and their maps go after `ANONYMOUS_RETENTION_DAYS` (90).

## Deleting

- **A map:** its concepts, states, lessons, assessments, study events and advisor messages go with it (`ON DELETE CASCADE`).
- **An account** (`accounts/removal.py`): its maps, the anonymous learners merged into it, its agreements and minutes of use (by cascade), its feedback notes and audit events (deleted by hand: no foreign key), its open invite, and its sign-in at the provider. The security log keeps the events with the email replaced (D69 G5). `model_usage` rows lose their learner.
- **Turning the activity log down** deletes what it had recorded (D69 G6).

## Conventions

- UUID keys for anything a URL names; `BigInteger` identities for logs.
- Times are `timestamptz`, always UTC. Days for analytics are in `ANALYTICS_TIME_ZONE`.
- JSON (`JSONB`) for what's read and written whole: a lesson's messages, sources, check progress.
- No foreign key where a row should outlive what it points at (`invited_by`, `updated_by`, `model_usage.curriculum_id`).
- **Adding a migration:** change `models.py`, then `docker compose exec backend alembic revision --autogenerate -m "what changed"`, read the file, and `alembic upgrade head`. Production runs migrations at start, under an advisory lock (`app/migrate.py`).
