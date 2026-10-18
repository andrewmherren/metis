// Typed client for the backend API (see backend/app/api/schemas.py).

export type ConceptStatus =
  | "locked"
  | "available"
  | "learning"
  | "passed"
  | "skipped"
  | "unproven";
export type CurriculumStatus = "generating" | "draft" | "active" | "failed";
export type BranchMode = "branch" | "fork";
export type LinkSource = "search" | "model";

export interface CurriculumSummary {
  id: string;
  topic: string;
  status: CurriculumStatus;
  created_at: string;
}

export interface Concept {
  key: string;
  title: string;
  area: string;
  summary: string;
  why_it_matters: string;
  prerequisites: string[];
  status: ConceptStatus;
  mastery: number;
  review_due: boolean;
  importance: number; // 1 (elective) .. 5 (essential)
  goal_relevance: number; // 0 (unrelated to their topic) .. 5 (answers it directly)
  priority: number; // 0-100, personal
  tags: { code: "most_important" | "shortest_to_goal" | "elective"; label: string }[]; // branch options
}

export interface Curriculum extends CurriculumSummary {
  error: string | null;
  branch_mode: BranchMode;
  resource_links: LinkSource;
  focus_concept: string | null;
  current_concept: string | null;
  lessons_to_goal: number | null; // fewest lessons to an idea serving the learner's goal
  recommended_to_goal: number | null; // lessons to cover all the essentials for their goal
  concepts: Concept[];
}

export type ChatMode = "answer" | "ask";

export interface Message {
  role: "tutor" | "learner";
  text: string;
  mode: ChatMode;
}

// A preview of where leaving the lesson leads; the real pick happens when the learner leaves.
export interface UpNext {
  kind: "lesson" | "choice" | "done";
  concept_key: string | null;
  reason: Lesson["reason"] | null;
  options: string[];
}

export interface Lesson {
  id: string;
  concept_key: string;
  reason: "new" | "continue" | "review" | "verify" | "probe" | "retrieval";
  why: string;
  explanation: string | null;
  example: string | null;
  new_terms: string[];
  gaps: string[];
  messages: Message[];
  finished: boolean;
  confidence: number; // the tutor's confidence (0..1) that you have this concept
  is_quick_check: boolean; // one round: no Answer/Ask switch or lesson controls
  can_advance: boolean; // "Next lesson" is open
  can_move_on: boolean; // "Move on anyway" is open
  up_next: UpNext | null; // lessons only
}

interface Suggestion {
  suggested: string | null;
  suggestion_reason: string | null;
}

export type NextStep =
  | ({ kind: "lesson"; lesson: Lesson; options: Concept[] } & Suggestion)
  | ({ kind: "choice"; lesson: null; options: Concept[] } & Suggestion)
  | ({ kind: "done"; lesson: null; options: Concept[] } & Suggestion);

export interface ReplyResult {
  lesson: Lesson;
  round_done: boolean;
  passed: boolean;
  status: ConceptStatus;
}

export interface QuestionResult {
  concept_key: string;
  concept_title: string;
  short_answer: string;
  parked: boolean;
}

export interface LessonResources {
  source: LinkSource;
  practice_ideas: string[];
  links: { title: string; why: string; url: string; kind: "search" | "direct" }[];
}

export interface Assessment {
  id: string;
  messages: Message[];
  finished: boolean;
  questions_left: number;
  level: string | null;
  summary: string | null;
  placed: string[];
}

// The learning gauge (TECH_SPEC D26): advisory only, across all maps.
export interface LoadReading {
  load: number; // 0-100
  zone: "green" | "yellow" | "red";
  reason_code: "fresh" | "sharp" | "accuracy" | "latency" | "daily";
  reason: string;
  session_minutes: number;
  today_minutes: number;
  daily_low: boolean; // the day's reserve is nearly spent
}

export interface DevNote {
  text: string;
  page: string;
  curriculum_id: string | null;
  lesson_id: string | null;
  client: Record<string, unknown>;
}

export class ApiError extends Error {}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === "string" ? data.detail : null;
    throw new ApiError(detail ?? `Something went wrong (error ${response.status}).`);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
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
    settings: { branch_mode?: BranchMode; resource_links?: LinkSource },
  ) => request<Curriculum>("PUT", `/curricula/${id}/settings`, settings),
  lessonResources: (lessonId: string) =>
    request<LessonResources>("GET", `/lessons/${lessonId}/resources`),
  deleteCurriculum: (id: string) => request<void>("DELETE", `/curricula/${id}`),
  next: (id: string) => request<NextStep>("POST", `/curricula/${id}/next`),
  choose: (id: string, conceptKey: string) =>
    request<NextStep>("POST", `/curricula/${id}/choose`, { concept_key: conceptKey }),
  startAt: (id: string, conceptKey: string) =>
    request<NextStep>("POST", `/curricula/${id}/start`, { concept_key: conceptKey }),
  moveOn: (id: string, conceptKey: string) =>
    request<Curriculum>("POST", `/curricula/${id}/move-on`, { concept_key: conceptKey }),
  reply: (lessonId: string, message: string, mode: ChatMode, latencyMs?: number | null) =>
    request<ReplyResult>("POST", `/lessons/${lessonId}/reply`, {
      message,
      mode,
      latency_ms: latencyMs ?? null,
    }),
  load: () => request<LoadReading>("GET", "/load"),
  advance: (lessonId: string) => request<NextStep>("POST", `/lessons/${lessonId}/advance`),
  startAssessment: (id: string) => request<Assessment>("POST", `/curricula/${id}/assessment`),
  replyAssessment: (assessmentId: string, message: string) =>
    request<Assessment>("POST", `/assessments/${assessmentId}/reply`, { message }),
  finishAssessment: (assessmentId: string) =>
    request<Assessment>("POST", `/assessments/${assessmentId}/finish`),
  config: () => request<{ dev_notes_enabled: boolean }>("GET", "/config"),
  addDevNote: (note: DevNote) => request<{ recorded: boolean }>("POST", "/dev-notes", note),
  ask: (id: string, question: string) =>
    request<QuestionResult>("POST", `/curricula/${id}/questions`, { question }),
};
