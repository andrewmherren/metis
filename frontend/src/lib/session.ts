// How long a sign-in lasts in this browser (TECH_SPEC D75; hooks/useSignInLimits.ts). The
// API refuses a sign-in over 14 days old itself; the idle limit is kept here, since only the
// browser knows it was left alone. Every tab shares the last-used time.

const DAY_MS = 24 * 60 * 60 * 1000;
export const IDLE_LIMIT_MS = 7 * DAY_MS;
export const SIGN_IN_LIMIT_MS = 14 * DAY_MS; // backend app/accounts/sessions.py
const NOTE_EVERY_MS = 60_000; // a last-used time needn't be written more often
const KEY = "signed-in-last-used";

/** Why the app signed the learner out by itself. */
export type SignedOutReason = "idle" | "too_old" | "ended";

export interface SignInState {
  now: number;
  lastUsed: number | null; // null: nothing recorded yet, so not idle
  signedInAt: number | null; // the token's auth_time, in ms
}

/** Whether this sign-in should end now, and why. */
export function sessionEnd({ now, lastUsed, signedInAt }: SignInState): SignedOutReason | null {
  if (signedInAt !== null && now - signedInAt > SIGN_IN_LIMIT_MS) return "too_old";
  if (lastUsed !== null && now - lastUsed > IDLE_LIMIT_MS) return "idle";
  return null;
}

function storage(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null; // blocked site data, some private windows
  }
}

let written = 0; // when this tab last wrote it

export function lastUsed(): number | null {
  try {
    const value = Number(storage()?.getItem(KEY));
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

/** The learner used the app. `force` on a new sign-in, which starts the count again. */
export function noteUsed(now = Date.now(), force = false): void {
  if (!force && now - written < NOTE_EVERY_MS) return;
  try {
    storage()?.setItem(KEY, String(now));
    written = now;
  } catch {
    // refused: the idle limit just isn't kept here; the 14 days still are
  }
}

export function forgetUsed(): void {
  written = 0;
  try {
    storage()?.removeItem(KEY);
  } catch {
    // nothing kept
  }
}
