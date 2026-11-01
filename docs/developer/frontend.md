# Frontend

React 19, TypeScript and Vite, as a single-page app. It holds no curriculum logic: the backend decides every step, and the frontend shows it. Code: `frontend/src/`.

## Layout

| Path | Holds |
|---|---|
| `main.tsx`, `App.tsx` | Start-up (theme, router, error reporting), the app shell: top bar, footer, routes, the agreement gate, the dialogs mounted once |
| `components/ErrorBoundary.tsx`, `lib/errorReport.ts` | A crash while drawing shows "Something went wrong" with **Reload**; it, and window errors and unhandled promises, are reported to `POST /api/client-errors` with the path and build (`VITE_APP_VERSION`, the commit). Details: [privacy-and-data.md](privacy-and-data.md#browser-error-reports-d87) |
| `account.tsx` | `AccountProvider` and `useAccount()`: client config, sign-in through react-oidc-context, `/api/me`, settings, sign-out. Reloads `me` when the API says `agreement_needed` |
| `api.ts` | Every API call, through one `request()` (below). Types come from `generated/api.ts` |
| `generated/api.ts` | Types generated from the backend's OpenAPI (`npm run gen:api`; `check:api` fails CI if stale) |
| `pages/` | One component per route |
| `components/` | Pieces of pages. `learn/` for the course page, `graph/` for map views, `admin/` for the dashboard, `legal/` for the documents and agreeing |
| `hooks/` | `useLearnFlow` (which step the course page shows, and every way between steps), `useCurriculum` (load a map, poll while it's drawn), `useDraft`, `useMapTab`, `useActivityHeartbeat` |
| `lib/` | Pure helpers, each with a `.test.ts`: wording, drafts, Markdown, rich text with citations, personal-info wording, engagement figures, links |
| `styles/` | One CSS file per area, plain CSS with variables for light and dark (`base.css`) |
| `public/` | Served as is: the favicon, and `email/brain.jpg`, the header of the app's emails (D74; re-render it with `scripts/render-email-image.mjs`) |
| `devContext.ts` | What the screen shows, kept for the Feedback button's context |

## Routes

| Path | Page | Who |
|---|---|---|
| `/` | `HomePage`: the topic box, the agreement box for a first map | Everyone |
| `/learn/:id` | `CurriculumPage` → `MapReview` (a draft) or `LearnView` | The map's owner |
| `/courses` | `CoursesPage`: My courses, Shared with you | Accounts |
| `/account?tab=` | `AccountPage`: Sign-in, Recent activity, Invites, Terms and privacy, Your data | Accounts |
| `/dev-settings` | `DevSettingsPage` | The `dev_settings` flag |
| `/admin` | `AdminPage` (the API checks rights; this only hides it) | Admins |
| `/legal`, `/legal/:kind` | The documents | Everyone, always |
| `/verify-email`, `/auth/callback` | Finishing an email link or a sign-in | Everyone |
| `/join` | `JoinPage`: an invite's **Join** button. Straight to the sign-up form; signed in, or no accounts: the start page. No address in the link: Cognito's sign-up form wouldn't fill it in, and it would end up in browser history and logs | Everyone |

`AgreementGate` (`components/legal/AgreementScreen.tsx`) replaces every page but `/legal`, `/account`, `/auth/callback` and `/verify-email` with the agreement screen while something needs agreeing to.

## Every request: `request()` in `api.ts`

```mermaid
flowchart TD
    R["request(method, path, body)"] --> F["fetch /api/... with the bearer token"]
    F -->|network error| T{"API healthy?"}
    F -->|"updating, or a gateway page (502/503/504)"| T
    T -- "no: wait (banner), check /api/health every 3 s" --> W{"back within 10 min?"}
    W -- no --> X["error: can't reach the app"]
    W -- yes --> S{"safe to resend?<br/>(a read, or refused before the API)"}
    T -- yes --> S
    S -- yes --> R
    S -- no --> MS["error MAYBE_SENT:<br/>check whether it went through; text kept"]
    F -->|"409 personal_info_found"| PI["PersonalInfoDialog:<br/>Cancel / Send without it / Send anyway"]
    PI -->|send or redacted| R
    PI -->|cancel| NS["error NOT_SENT; logged"]
    F -->|"agreement_needed"| AG["tell the account layer → agreement screen"]
    F -->|"other error"| E["ApiError(detail, status, code)"]
    F -->|ok| OK["JSON"]
```

- Errors carry the API's `code`, so callers can react (`map_limit_anonymous`, `agreement_out_of_date`, ...). The API's `detail` is already plain words (`api/wording.py`).
- A request waits through at most 3 updates in a row (D66).

## The course page

`LearnView` has two columns on wide screens (the map, and the lesson or step) and, up to 900px wide, the conversation full screen with the map in a drawer (D64).
- `useLearnFlow` holds the phase: loading, lesson, revisit, choice, assessment, done, error. Every action (next, choose, move on, assess) asks the API and shows what comes back.
- `MapPanel`: the Outline and Graph tabs (D63), the course tools, Up next, the path to the goal, the learning gauge.
- `LessonPanel` and `LessonChat`: the lesson, the Answer / Ask switch, the meter, Next lesson; `RevisitPanel` for an idea already learned.
- Map views sit behind `ConceptMap` (`components/graph/`): `OutlineMap`, `LayeredMap` (dagre, the default graph), `ConceptGraph` (the force-directed web). Each takes `MapViewProps`.

## Conventions

- **Words:** plain, positive, short. No "failed": a missed idea is "Keep practicing" (D17). Shared phrasing in `lib/wording.ts`.
- **State:** server state comes from the API each time; only conveniences go in `localStorage` (drafts, the map tab, the theme before sign-in), always wrapped so a blocked storage still works.
- **Links** are checked to be plain http(s) before they're shown (`lib/links.ts`), as the backend checks them too.
- **No HTML from text:** the Markdown and rich-text renderers build React elements, never `dangerouslySetInnerHTML`.
- **Styles** per component; colors from CSS variables so both themes work.
- **Checks:** `docker compose exec frontend sh -c "npx tsc --noEmit -p . && npx eslint . && npx vitest run"`. After changing the API, `npm run gen:api`.
- **New dependency:** `docker compose exec frontend npm install <pkg>@<exact version>`, then rebuild the containers with `-V` ([setup.md](setup.md#updating-dependencies)).
