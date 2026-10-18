// Typed client for the backend API. The types are generated from the backend's OpenAPI
// schema (`npm run gen:api` → src/generated/api.ts), so they can't drift from
// backend/app/api/schemas.py (code review #7). Only names and a few narrowings live here.

import type { components } from "./generated/api";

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
export type LessonResources = Schemas["LessonResources"];
export type Assessment = Schemas["AssessmentOut"];
export type LoadReading = Schemas["LoadOut"]; // the learning gauge (TECH_SPEC D26)
export type DevNote = Schemas["DevNoteRequest"];
type SettingsRequest = Schemas["SettingsRequest"];

// The API guarantees a lesson exactly when kind is "lesson"; this narrowing says so.
type NextOut = Schemas["NextOut"];
export type NextStep = Omit<NextOut, "kind" | "lesson"> &
  ({ kind: "lesson"; lesson: Lesson } | { kind: "choice" | "done"; lesson: null });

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
    settings: Partial<SettingsRequest>,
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
