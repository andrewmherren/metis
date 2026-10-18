import type { Message } from "../api";

/**
 * Order the conversation for display (TECH_SPEC D25). A check question waits until the
 * learner answers it: questions they ask meanwhile show before it, so the asking follows on
 * from the tutor's last reply and the question comes back just as they return to answering.
 * When no question is open (a passed lesson waiting for "More questions"), the tutor's last
 * message is feedback, so nothing waits.
 */
export function arrange(
  messages: Message[],
  questionOpen = true,
): { shown: Message[]; waiting: Message | null } {
  const shown: Message[] = [];
  let waiting: Message | null = null;
  for (const m of messages) {
    if (m.mode === "ask") {
      shown.push(m);
    } else if (m.role === "tutor") {
      if (waiting) shown.push(waiting); // feedback on an answer, not a question
      waiting = m;
    } else {
      if (waiting) shown.push(waiting);
      shown.push(m);
      waiting = null;
    }
  }
  if (waiting && !questionOpen) {
    // Feedback goes before the questions asked after it, where it was said.
    const at = messages.indexOf(waiting);
    const later = shown.filter((m) => messages.indexOf(m) > at);
    return { shown: [...shown.slice(0, shown.length - later.length), waiting, ...later], waiting: null };
  }
  return { shown, waiting };
}
