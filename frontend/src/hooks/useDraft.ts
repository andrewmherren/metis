import { useEffect, useRef, useState } from "react";

import { loadDraft, saveDraft } from "../lib/drafts";

const SAVE_AFTER_MS = 400; // after typing pauses, not on every key

/**
 * A text box's contents, kept in this browser until sent (TECH_SPEC D66; lib/drafts.ts).
 * `key` names what it's for, like `lesson:<id>`; null while that isn't known yet (nothing
 * is kept). Use it like useState; setting "" (after sending) forgets the draft.
 */
export function useDraft(key: string | null): [string, (text: string) => void] {
  const [state, setState] = useState(() => ({ key, text: key ? loadDraft(key) : "" }));
  if (state.key !== key) {
    // Another lesson or course in the same box (React's "adjust state while rendering").
    setState({ key, text: key ? loadDraft(key) : "" });
  }
  const text = state.key === key ? state.text : "";
  const unsaved = useRef<{ key: string; text: string } | null>(null);

  useEffect(() => {
    if (!key) return;
    unsaved.current = { key, text };
    const timer = setTimeout(
      () => {
        saveDraft(key, text);
        unsaved.current = null;
      },
      text ? SAVE_AFTER_MS : 0,
    );
    return () => clearTimeout(timer);
  }, [key, text]);

  // Leaving before the pause is up still keeps it: a refused send puts the text back just
  // as something else can take the screen (the agreement screen, D67).
  useEffect(
    () => () => {
      if (unsaved.current) saveDraft(unsaved.current.key, unsaved.current.text);
    },
    [],
  );

  return [text, (next: string) => setState({ key, text: next })];
}
