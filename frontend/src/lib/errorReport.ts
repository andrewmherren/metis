/**
 * Reports the web app's own errors to the API (TECH_SPEC D87), so a crash in a tester's
 * browser doesn't go unnoticed. Only what broke: the error's message and stack, the page's
 * path and the build. Never page content or anything typed; the API also strips queries.
 */
import { currentAccessToken } from "../api";

export type ErrorKind = "error" | "rejection" | "render";

export interface ErrorReport {
  kind: ErrorKind;
  message: string;
  stack: string;
  page: string;
  build: string;
}

export const MAX_PER_PAGE = 5; // a crash loop sends a few, not thousands
const MESSAGE_CHARS = 500;
const STACK_CHARS = 4000;

/** Errors that aren't ours to fix: browser extensions, and a harmless layout warning. */
function ignored(message: string, stack: string): boolean {
  return (
    /(chrome|moz|safari(-web)?)-extension:\/\//.test(stack) ||
    message.includes("ResizeObserver loop")
  );
}

/** The report for whatever was thrown, or null if it isn't worth sending. */
export function describe(
  kind: ErrorKind,
  reason: unknown,
  page: string,
  build: string,
  extraStack = "",
): ErrorReport | null {
  const error = reason instanceof Error ? reason : null;
  const message = (error ? `${error.name}: ${error.message}` : String(reason ?? "unknown")).slice(
    0,
    MESSAGE_CHARS,
  );
  const stack = `${error?.stack ?? ""}${extraStack}`.slice(0, STACK_CHARS);
  if (ignored(message, stack)) return null;
  return { kind, message, stack, page, build };
}

/** Sends each distinct error once, and at most MAX_PER_PAGE per page load. */
export class Reporter {
  private sent = 0;
  private readonly seen = new Set<string>();

  constructor(private readonly send: (report: ErrorReport) => void) {}

  report(report: ErrorReport | null): void {
    if (!report || this.sent >= MAX_PER_PAGE) return;
    const key = `${report.message}\n${report.stack}`;
    if (this.seen.has(key)) return;
    this.seen.add(key);
    this.sent += 1;
    this.send(report);
  }
}

function post(report: ErrorReport): void {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = currentAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  // keepalive: it still goes if the page is closing. Reporting must never cause an error.
  fetch("/api/client-errors", {
    method: "POST",
    headers,
    body: JSON.stringify(report),
    keepalive: true,
  }).catch(() => undefined);
}

const reporter = new Reporter(post);
const BUILD = import.meta.env.VITE_APP_VERSION || "dev";

/** Report something that went wrong; React's error boundary calls this too. */
export function reportError(kind: ErrorKind, reason: unknown, extraStack = ""): void {
  try {
    reporter.report(describe(kind, reason, window.location.pathname, BUILD, extraStack));
  } catch {
    // never let reporting an error be another error
  }
}

/** Listen for errors nothing else caught, for the whole page. */
export function installErrorReporting(): void {
  window.addEventListener("error", (event) => reportError("error", event.error ?? event.message));
  window.addEventListener("unhandledrejection", (event) => reportError("rejection", event.reason));
}
