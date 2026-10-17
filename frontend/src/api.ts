// Typed client for the backend API (see backend/app/api/schemas.py).

export type ConceptStatus = "locked" | "available" | "in_progress" | "mastered" | "review_due";

export interface CurriculumSummary {
  id: string;
  topic: string;
  status: "draft" | "active";
  created_at: string;
}

export interface Concept {
  key: string;
  title: string;
  summary: string;
  why_it_matters: string;
  prerequisites: string[];
  status: ConceptStatus;
  mastery: number;
}

export interface Curriculum extends CurriculumSummary {
  concepts: Concept[];
}

export interface Lesson {
  id: string;
  concept_key: string;
  reason: "review" | "continue" | "new";
  explanation: string;
  example: string;
  check_question: string;
  new_terms: string[];
}

export interface AnswerResult {
  score: number;
  feedback: string;
  misconceptions: string[];
  mastery: number;
  mastered: boolean;
}

export interface QuestionResult {
  concept_key: string;
  concept_title: string;
  short_answer: string;
  parked: boolean;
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
  createCurriculum: (topic: string) => request<Curriculum>("POST", "/curricula", { topic }),
  getCurriculum: (id: string) => request<Curriculum>("GET", `/curricula/${id}`),
  approve: (id: string) => request<Curriculum>("POST", `/curricula/${id}/approve`),
  deleteCurriculum: (id: string) => request<void>("DELETE", `/curricula/${id}`),
  currentLesson: (id: string) =>
    request<{ lesson: Lesson | null }>("POST", `/curricula/${id}/lesson`),
  answer: (lessonId: string, answer: string) =>
    request<AnswerResult>("POST", `/lessons/${lessonId}/answer`, { answer }),
  ask: (id: string, question: string) =>
    request<QuestionResult>("POST", `/curricula/${id}/questions`, { question }),
};
