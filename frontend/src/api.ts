// Typed client for the backend API. The types are generated from the backend's OpenAPI
// schema (`npm run gen:api` → src/generated/api.ts), so they can't drift from
// backend/app/api/schemas.py (TECH_SPEC D31). Only names and a few narrowings live here.

import type { components } from "./generated/api";
import type { PersonalKind, Where } from "./lib/personalInfo";

type Schemas = components["schemas"];

export type CurriculumSummary = Schemas["CurriculumSummary"];
export type CurriculumStatus = CurriculumSummary["status"];
export type Curriculum = Schemas["CurriculumOut"];
export type Concept = Schemas["ConceptOut"];
export type ConceptStatus = Concept["status"];
export type BranchMode = Curriculum["branch_mode"];
export type LinkSource = Curriculum["resource_links"];
export type Message = Schemas["Message"];
export type ChatMode = Message["mode"];
export type Lesson = Schemas["LessonOut"];
export type UpNext = Schemas["UpNextOut"]; // where leaving a lesson leads (a preview)
export type ReplyResult = Schemas["ReplyOut"];
export type QuestionResult = Schemas["QuestionOut"];
export type Course = Schemas["CourseOut"]; // a map on "My courses" (TECH_SPEC D39)
export type Revisit = Schemas["RevisitOut"]; // a learned concept as the learner left it
export type PastSession = Schemas["PastSessionOut"];
export type LessonResources = Schemas["LessonResources"];
export type Assessment = Schemas["AssessmentOut"];
export type LoadReading = Schemas["LoadOut"]; // the learning gauge (TECH_SPEC D26)
export type Feedback = Schemas["FeedbackRequest"];
export type ClientConfig = Schemas["ClientConfig"];
export type AuthConfig = NonNullable<ClientConfig["auth"]>;
export type Me = Schemas["MeOut"]; // the learner: anonymous or signed in (TECH_SPEC D27)
export type AccountSettings = Me["settings"];
export type AuditLevel = AccountSettings["audit_level"];
export type TwoStepStart = Schemas["TwoStepStartOut"]; // an authenticator secret (review S18)
// The admin dashboard (TECH_SPEC D38)
export type Knob = Schemas["KnobOut"];
export type AdminUser = Schemas["UserOut"]; // a learner on the Users tab (D45)
export type UserPage = Schemas["UserPageOut"];
export type ModelKey = Schemas["SecretOut"]; // write-only: a hint, never the value (D42)
export type Usage = Schemas["UsageOut"];
export type Invite = Schemas["InviteOut"];
export type Group = Schemas["GroupOut"]; // a user group (D55)
export type FeatureFlag = Schemas["FeatureOut"]; // a feature flag (D56)
export type MyInvite = Schemas["MyInviteOut"];
export type AdvisorMessage = Schemas["AdvisorMessageOut"]; // the course advisor (D59)
export type Share = Schemas["ShareOut"]; // a course offered by email (D60)
export type FeedbackNote = Schemas["FeedbackNoteOut"];
export type FeedbackSender = Schemas["FeedbackSenderOut"];
export type TimelineEvent = Schemas["TimelineEventOut"];
export type Engagement = Schemas["EngagementOut"]; // how the app is used, in aggregate (D70)
export type LegalSummary = Schemas["DocumentSummaryOut"]; // a document in force (D67)
export type LegalDocument = Schemas["DocumentOut"];
export type DocumentRef = Schemas["DocumentRefOut"]; // one still to agree to
export type Agreed = Schemas["AgreedOut"];

interface FeedbackFilter {
  includeResolved: boolean;
  learnerId?: string;
  anonymousOnly?: boolean;
}

function feedbackQuery(filter: FeedbackFilter): URLSearchParams {
  const query = new URLSearchParams({ include_resolved: String(filter.includeResolved) });
  if (filter.learnerId) query.set("learner_id", filter.learnerId);
  if (filter.anonymousOnly) query.set("anonymous_only", "true");
  return query;
}
type SettingsRequest = Schemas["SettingsRequest"];

// The API guarantees a lesson exactly when kind is "lesson"; this narrowing says so.
type NextOut = Schemas["NextOut"];
export type NextStep = Omit<NextOut, "kind" | "lesson"> &
  ({ kind: "lesson"; lesson: Lesson } | { kind: "choice" | "rest" | "done"; lesson: null });

/** A failed request: the sentence to show, and the code to act on (backend app/errors.py). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string | null = null,
  ) {
    super(message);
  }
}

// The signed-in learner's access token, provided by the auth layer (src/account.tsx).
let accessToken: () => string | undefined = () => undefined;

export function setAccessTokenSource(source: () => string | undefined): void {
  accessToken = source;
}

/** The signed-in learner's token now, for calls the provider authorizes with it. */
export function currentAccessToken(): string | undefined {
  return accessToken();
}

/** Personal information found in what the learner wrote (TECH_SPEC D62): what, and the
 * text without it. The learner decides; see PersonalInfoDialog. */
export interface PersonalInfoFound {
  where: Where;
  field: string; // the request field the text came in
  kinds: PersonalKind[];
  redacted: string;
}
export type PersonalInfoAnswer = "send" | "removed" | "cancel";

let askAboutPersonalInfo: (found: PersonalInfoFound) => Promise<PersonalInfoAnswer> = () =>
  Promise.resolve("cancel");

/** Set by the dialog when it mounts, like the token source above. */
export function setPersonalInfoAsker(
  ask: (found: PersonalInfoFound) => Promise<PersonalInfoAnswer>,
): void {
  askAboutPersonalInfo = ask;
}

/** The learner cancelled sending: callers keep the draft and show this. */
export const NOT_SENT = "not_sent";

// The terms changed, or were never agreed to, while the app was open (TECH_SPEC D67): the
// API refuses with this code, and the account layer reloads the learner, which brings up
// the agreement screen.
export const AGREEMENT_NEEDED = "agreement_needed";
const agreementListeners = new Set<() => void>();

export function onAgreementNeeded(listener: () => void): () => void {
  agreementListeners.add(listener);
  return () => agreementListeners.delete(listener);
}

// The API refused the sign-in (expired, or over its 14 days, TECH_SPEC D75): the account
// layer renews it or signs out.
export const SIGN_IN_EXPIRED = "sign_in_expired";
const signInListeners = new Set<() => void>();

export function onSignInExpired(listener: () => void): () => void {
  signInListeners.add(listener);
  return () => signInListeners.delete(listener);
}

// --- the app updating (TECH_SPEC D66) ---
// During a deploy the API restarts for a minute or two. The proxy answers meanwhile with
// {"code": "updating"}; CloudFront, if the proxy restarts too, with a page of its own. Either
// way the request waits for the API to come back and is sent again, while a banner says
// what's happening. One that may already have run (a timeout, a dropped connection, for
// anything but a read) isn't sent twice: the learner is told to check.

const HEALTH_EVERY_MS = 3000;
const GIVE_UP_AFTER_MS = 10 * 60 * 1000;
const MAX_WAITS = 3; // updates in a row one request waits through

type UpdatingListener = (updating: boolean) => void;
const updatingListeners = new Set<UpdatingListener>();
let waiting = 0; // requests waiting for the API right now

/** Called with true while requests wait for the app to come back; false when they may go. */
export function onUpdating(listener: UpdatingListener): () => void {
  updatingListeners.add(listener);
  return () => updatingListeners.delete(listener);
}

function setWaiting(change: 1 | -1) {
  const before = waiting > 0;
  waiting += change;
  if (before !== waiting > 0) updatingListeners.forEach((listener) => listener(waiting > 0));
}

function healthy(): Promise<boolean> {
  return fetch("/api/health", { cache: "no-store" })
    .then((r) => r.ok)
    .catch(() => false);
}

/** Waits, with the banner up, until the API answers its health check; false if it never
 * does. */
async function backAgain(): Promise<boolean> {
  setWaiting(1);
  try {
    const deadline = Date.now() + GIVE_UP_AFTER_MS;
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, HEALTH_EVERY_MS));
      if (await healthy()) return true;
    }
    return false;
  } finally {
    setWaiting(-1);
  }
}

/** The app updating, as the proxy says it, or a gateway's own error page. */
function isUpdating(status: number, data: unknown): boolean {
  if (isRecord(data) && data.code === "updating") return true;
  return [502, 503, 504].includes(status) && !isRecord(data); // not our API's JSON
}

export const MAYBE_SENT = "maybe_sent";

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  waits = 0,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = accessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const read = method === "GET";

  // Something between here and the API failed. If the API is down (an update), wait for
  // it with the banner up; if it's fine, the connection dropped (a phone locking its
  // screen mid-request, say): no banner, and nothing said about updates. Then send again
  // if that's safe (see above).
  async function afterTrouble(safeToResend: boolean): Promise<T> {
    const down = waits >= MAX_WAITS || !(await healthy());
    if (down && (waits >= MAX_WAITS || !(await backAgain()))) {
      throw new ApiError(
        `Can't reach ${import.meta.env.VITE_APP_NAME} right now. Please try again in a few ` +
          "minutes.",
        503,
        "updating",
      );
    }
    if (safeToResend) return request<T>(method, path, body, waits + 1);
    throw new ApiError(
      (down
        ? "The app updated while this was being sent."
        : "The connection dropped while this was being sent.") +
        " Check whether it went through; your text is still here if not.",
      503,
      MAYBE_SENT,
    );
  }

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    // Offline, or the connection dropped: a write may have arrived.
    return afterTrouble(read);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (isUpdating(response.status, data)) {
      // Refused before reaching the API (502, 503) is safe to resend; a timeout may have run.
      return afterTrouble(read || response.status !== 504);
    }
    if (data?.code === "personal_info_found" && data.found && isRecord(body)) {
      return resendAfterAsking<T>(method, path, body, data.found as PersonalInfoFound);
    }
    throw refusal(response.status, data);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

/** The API's refusal as an error to show, telling whoever listens when it's about the
 * terms or the sign-in. */
function refusal(status: number, data: unknown): ApiError {
  const detail = isRecord(data) && typeof data.detail === "string" ? data.detail : null;
  const code = isRecord(data) && typeof data.code === "string" ? data.code : null;
  if (code === AGREEMENT_NEEDED) agreementListeners.forEach((listener) => listener());
  if (code === SIGN_IN_EXPIRED) signInListeners.forEach((listener) => listener());
  return new ApiError(detail ?? `Something went wrong (error ${status}).`, status, code);
}

/** Ask the learner, then send again with their answer (or record that they didn't). */
async function resendAfterAsking<T>(
  method: string,
  path: string,
  body: Record<string, unknown>,
  found: PersonalInfoFound,
): Promise<T> {
  const answer = await askAboutPersonalInfo(found);
  if (answer === "cancel") {
    void request("POST", "/personal-info/not-sent", { where: found.where, kinds: found.kinds })
      .catch(() => undefined); // only the log; the learner's draft is what matters
    throw new ApiError("Not sent. You can edit it and send it again.", 409, NOT_SENT);
  }
  const resent: Record<string, unknown> = {
    ...body,
    personal_info: { choice: answer, kinds: found.kinds },
  };
  if (answer === "removed") resent[found.field] = found.redacted;
  return request<T>(method, path, resent);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export const api = {
  listCurricula: () => request<CurriculumSummary[]>("GET", "/curricula"),
  createCurriculum: (topic: string) =>
    request<CurriculumSummary>("POST", "/curricula", { topic }),
  getCurriculum: (id: string) => request<Curriculum>("GET", `/curricula/${id}`),
  approve: (id: string, branchMode: BranchMode) =>
    request<Curriculum>("POST", `/curricula/${id}/approve`, { branch_mode: branchMode }),
  updateSettings: (
    id: string,
    settings: Partial<SettingsRequest>,
  ) => request<Curriculum>("PUT", `/curricula/${id}/settings`, settings),
  lessonResources: (lessonId: string) =>
    request<LessonResources>("POST", `/lessons/${lessonId}/resources`),
  courses: () => request<Course[]>("GET", "/courses"),
  deleteCurriculum: (id: string) => request<void>("DELETE", `/curricula/${id}`),
  next: (id: string) => request<NextStep>("POST", `/curricula/${id}/next`),
  choose: (id: string, conceptKey: string) =>
    request<NextStep>("POST", `/curricula/${id}/choose`, { concept_key: conceptKey }),
  startAt: (id: string, conceptKey: string) =>
    request<NextStep>("POST", `/curricula/${id}/start`, { concept_key: conceptKey }),
  history: (id: string, conceptKey: string) =>
    request<Revisit>("GET", `/curricula/${id}/concepts/${encodeURIComponent(conceptKey)}/history`),
  moveOn: (id: string, conceptKey: string) =>
    request<Curriculum>("POST", `/curricula/${id}/move-on`, { concept_key: conceptKey }),
  reply: (lessonId: string, message: string, mode: ChatMode, latencyMs?: number | null) =>
    request<ReplyResult>("POST", `/lessons/${lessonId}/reply`, {
      message,
      mode,
      latency_ms: latencyMs ?? null,
    }),
  load: () => request<LoadReading>("GET", "/load"),
  more: (lessonId: string) => request<ReplyResult>("POST", `/lessons/${lessonId}/more`),
  // Sharing a course (TECH_SPEC D60).
  shareCourse: (id: string, email: string) =>
    request<Share>("POST", `/curricula/${id}/shares`, { email }),
  courseShares: (id: string) => request<Share[]>("GET", `/curricula/${id}/shares`),
  withdrawShare: (shareId: string) => request<void>("DELETE", `/shares/${shareId}`),
  sharedWithMe: () => request<Share[]>("GET", "/shares"),
  acceptShare: (shareId: string) =>
    request<CurriculumSummary>("POST", `/shares/${shareId}/accept`),
  declineShare: (shareId: string) => request<void>("POST", `/shares/${shareId}/decline`),
  // The course advisor (TECH_SPEC D59).
  advisor: (id: string) => request<AdvisorMessage[]>("GET", `/curricula/${id}/advisor`),
  askAdvisor: (id: string, question: string) =>
    request<AdvisorMessage[]>("POST", `/curricula/${id}/advisor`, { question }),
  clearAdvisor: (id: string) => request<void>("DELETE", `/curricula/${id}/advisor`),
  // After the map's level changed: the lesson and a waiting question, at the new level (D54).
  rewriteLesson: (lessonId: string) =>
    request<ReplyResult>("POST", `/lessons/${lessonId}/rewrite`),
  // During a quick check: the lesson on its idea, to look back at (D68).
  reviewLesson: (lessonId: string) =>
    request<ReplyResult>("POST", `/lessons/${lessonId}/review`),
  advance: (lessonId: string) => request<NextStep>("POST", `/lessons/${lessonId}/advance`),
  startAssessment: (id: string) => request<Assessment>("POST", `/curricula/${id}/assessment`),
  replyAssessment: (assessmentId: string, message: string) =>
    request<Assessment>("POST", `/assessments/${assessmentId}/reply`, { message }),
  finishAssessment: (assessmentId: string) =>
    request<Assessment>("POST", `/assessments/${assessmentId}/finish`),
  config: () => request<ClientConfig>("GET", "/config"),
  me: () => request<Me>("GET", "/me"),
  updateMe: (settings: Partial<AccountSettings>) => request<Me>("PUT", "/me/settings", settings),
  signIn: () => request<Me>("POST", "/session"),
  sendVerification: () => request<void>("POST", "/me/verify-email"),
  twoStep: () => request<Schemas["TwoStepOut"]>("GET", "/me/two-step"),
  securityLog: () => request<Schemas["SecurityEntryOut"][]>("GET", "/me/security"),
  deleteAccount: (email: string) => request<void>("DELETE", "/me", { email }),
  exportMyData: () => request<Record<string, unknown>>("GET", "/me/export"),
  // The terms, privacy policy and the rest, and agreeing to them (TECH_SPEC D67).
  legal: () => request<LegalSummary[]>("GET", "/legal"),
  legalDocument: (kind: string) =>
    request<LegalDocument>("GET", `/legal/${encodeURIComponent(kind)}`),
  agree: (versions: Record<string, string>) =>
    request<Agreed[]>("POST", "/agreements", { versions }),
  myAgreements: () => request<Agreed[]>("GET", "/me/agreements"),
  activity: () => request<void>("POST", "/activity"), // a minute of use (D70)
  // Dev settings, for those the flag is on for (TECH_SPEC D57).
  setDevOptions: (change: Schemas["DevOptionsChange"]) =>
    request<Schemas["DevOptionsOut"]>("PUT", "/me/dev-options", change),
  // Invites from people with the invites feature (TECH_SPEC D56).
  myInvites: () => request<MyInvite[]>("GET", "/me/invites"),
  inviteSomeone: (email: string) => request<MyInvite>("POST", "/me/invites", { email }),
  withdrawInvite: (email: string) =>
    request<void>("DELETE", `/me/invites/${encodeURIComponent(email)}`),
  startTwoStep: () => request<TwoStepStart>("POST", "/me/two-step"),
  confirmTwoStep: (code: string) =>
    request<Schemas["TwoStepOut"]>("POST", "/me/two-step/confirm", { code }),
  verifyEmail: (token: string) => request<void>("POST", "/verify-email", { token }), // after signing in: bring over anonymous maps
  sendFeedback: (note: Feedback) => request<Schemas["FeedbackOut"]>("POST", "/feedback", note),
  admin: {
    settings: () => request<Knob[]>("GET", "/admin/settings"),
    changeSettings: (changes: Record<string, unknown>) =>
      request<Knob[]>("PUT", "/admin/settings", { changes }),
    users: (filters: {
      query: string;
      kind: string;
      adminsOnly: boolean;
      notAgreed: boolean; // only those yet to agree to a current document (D67)
      page: number;
    }) => {
      const params = new URLSearchParams({
        kind: filters.kind,
        admins_only: String(filters.adminsOnly),
        not_agreed: String(filters.notAgreed),
        page: String(filters.page),
      });
      if (filters.query) params.set("query", filters.query);
      return request<UserPage>("GET", `/admin/users?${params}`);
    },
    setAdmin: (id: string, admin: boolean) =>
      request<AdminUser>("PUT", `/admin/users/${id}/admin`, { admin }),
    // Feature flags (TECH_SPEC D56).
    features: () => request<FeatureFlag[]>("GET", "/admin/features"),
    setFeature: (key: string, mode: string, groupIds: string[]) =>
      request<FeatureFlag[]>("PUT", `/admin/features/${key}`, { mode, group_ids: groupIds }),
    // User groups (TECH_SPEC D55).
    groups: () => request<Group[]>("GET", "/admin/groups"),
    createGroup: (name: string) => request<Group[]>("POST", "/admin/groups", { name }),
    renameGroup: (id: string, name: string) =>
      request<Group[]>("PUT", `/admin/groups/${id}`, { name }),
    deleteGroup: (id: string) => request<Group[]>("DELETE", `/admin/groups/${id}`),
    setUserGroups: (id: string, groupIds: string[]) =>
      request<AdminUser>("PUT", `/admin/users/${id}/groups`, { group_ids: groupIds }),
    setInviteGroups: (email: string, groupIds: string[]) =>
      request<Invite[]>("PUT", `/admin/invites/${encodeURIComponent(email)}/groups`, {
        group_ids: groupIds,
      }),
    // Which AI models teach someone: their own profile, or null for the default (D57).
    setProfile: (id: string, profile: string | null) =>
      request<AdminUser>("PUT", `/admin/users/${id}/profile`, { profile }),
    // Whether the course advisor may search the web for them (TECH_SPEC D96).
    setAdvisorSearch: (id: string, allowed: boolean) =>
      request<AdminUser>("PUT", `/admin/users/${id}/advisor-search`, { allowed }),
    // Lock an account (signing it out everywhere) or unlock it (TECH_SPEC D61).
    setLocked: (id: string, locked: boolean) =>
      request<AdminUser>("PUT", `/admin/users/${id}/locked`, { locked }),
    deleteUser: (id: string) => request<void>("DELETE", `/admin/users/${id}`),
    secrets: () => request<ModelKey[]>("GET", "/admin/secrets"),
    setSecret: (name: string, value: string) =>
      request<ModelKey[]>("PUT", `/admin/secrets/${encodeURIComponent(name)}`, { value }),
    removeSecret: (name: string) =>
      request<ModelKey[]>("DELETE", `/admin/secrets/${encodeURIComponent(name)}`),
    usage: (days: number) => request<Usage>("GET", `/admin/usage?days=${days}`),
    engagement: (days: number) =>
      request<Engagement>("GET", `/admin/engagement?days=${days}`),
    invites: () => request<Invite[]>("GET", "/admin/invites"),
    invite: (email: string, send: boolean) =>
      request<Invite>("POST", "/admin/invites", { email, send }),
    revokeInvite: (email: string) =>
      request<void>("DELETE", `/admin/invites/${encodeURIComponent(email)}`),
    feedback: (filter: FeedbackFilter) =>
      request<FeedbackNote[]>("GET", `/admin/feedback?${feedbackQuery(filter)}`),
    // Notes as one Markdown file for Claude (TECH_SPEC D47, D49). Safe: the listed notes,
    // with only what the app recorded. Full: the notes named, with what people wrote.
    exportFeedback: (filter: FeedbackFilter) =>
      request<Schemas["FeedbackExportOut"]>(
        "GET",
        `/admin/feedback/export?level=safe&${feedbackQuery(filter)}`,
      ),
    exportFullFeedback: (ids: number[]) =>
      request<Schemas["FeedbackExportOut"]>(
        "GET",
        `/admin/feedback/export?level=full&${ids.map((id) => `ids=${id}`).join("&")}`,
      ),
    resolveMany: (ids: number[], resolved = true) =>
      request<Schemas["ResolveManyOut"]>("POST", "/admin/feedback/resolved", { ids, resolved }),
    feedbackSenders: () => request<FeedbackSender[]>("GET", "/admin/feedback/senders"),
    timeline: (noteId: number) =>
      request<TimelineEvent[]>("GET", `/admin/feedback/${noteId}/timeline`),
    resolve: (noteId: number, resolved: boolean) =>
      request<FeedbackNote>("PUT", `/admin/feedback/${noteId}/resolved`, { resolved }),
  },
  ask: (id: string, question: string) =>
    request<QuestionResult>("POST", `/curricula/${id}/questions`, { question }),
};
