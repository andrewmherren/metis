// What a learner has typed but not sent, kept in this browser so a reload, a closed tab or
// an update doesn't lose it (TECH_SPEC D66). Privacy:
// - It never leaves the device: not sent to the server, not in feedback context.
// - Keyed by the lesson or course it belongs to, which only its owner can open, so another
//   learner on the same browser never sees it in the app.
// - Gone after a few days, when it's sent, and for every draft at sign-out, so a shared
//   computer doesn't keep it for the next person.
// - Capped at the API's own length limit.

const PREFIX = "draft:";
const MAX_AGE_MS = 3 * 24 * 60 * 60 * 1000;
const MAX_CHARS = 8000; // backend api/schemas.py TEXT_CAP

interface Stored {
  text: string;
  at: number;
}

function storage(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null; // blocked site data, some private windows
  }
}

export function loadDraft(key: string, now = Date.now()): string {
  const store = storage();
  try {
    const raw = store?.getItem(PREFIX + key);
    if (!raw) return "";
    const saved = JSON.parse(raw) as Stored;
    if (typeof saved.text !== "string" || now - saved.at > MAX_AGE_MS) {
      store?.removeItem(PREFIX + key);
      return "";
    }
    return saved.text;
  } catch {
    return "";
  }
}

export function saveDraft(key: string, text: string, now = Date.now()): void {
  const store = storage();
  try {
    if (!text.trim()) store?.removeItem(PREFIX + key);
    else store?.setItem(PREFIX + key, JSON.stringify({ text: text.slice(0, MAX_CHARS), at: now }));
  } catch {
    // full or refused: the draft just isn't kept
  }
}

/** Every draft, or only those older than the limit. */
export function clearDrafts({ expiredOnly = false, now = Date.now() } = {}): void {
  const store = storage();
  if (!store) return;
  try {
    const keys = Array.from({ length: store.length }, (_, i) => store.key(i)).filter(
      (k): k is string => k?.startsWith(PREFIX) ?? false,
    );
    for (const key of keys) {
      if (!expiredOnly) {
        store.removeItem(key);
        continue;
      }
      const saved = JSON.parse(store.getItem(key) ?? "null") as Stored | null;
      if (!saved || now - saved.at > MAX_AGE_MS) store.removeItem(key);
    }
  } catch {
    // nothing to tidy
  }
}
