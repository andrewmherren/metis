import { useEffect, useRef, useState } from "react";

const TYPE_MS = 55; // per character typed
const DELETE_MS = 25; // per character deleted
const HOLD_MS = 1600; // a finished example stays this long
const GAP_MS = 400; // empty pause before the next one

/**
 * Types each example out one character at a time, holds it, deletes it, then types the next.
 * Returns the text to show (meant for a placeholder, so it never fights the learner's typing).
 * While `paused` it shows nothing, and it starts over from the next example when resumed.
 * With reduced motion it shows whole examples in turn instead.
 */
export function useTypewriter(examples: readonly string[], paused: boolean): string {
  const [text, setText] = useState("");
  const next = useRef(0); // which example comes next, kept across pauses

  useEffect(() => {
    if (paused || examples.length === 0) return;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let shown = 0;
    let deleting = false;
    let timer: number;

    const step = () => {
      const example = examples[next.current % examples.length];
      if (reducedMotion) {
        setText(example);
        next.current += 1;
        timer = window.setTimeout(step, HOLD_MS * 2);
        return;
      }
      if (!deleting) {
        shown += 1;
        setText(example.slice(0, shown));
        if (shown < example.length) timer = window.setTimeout(step, TYPE_MS);
        else {
          deleting = true;
          timer = window.setTimeout(step, HOLD_MS);
        }
        return;
      }
      shown -= 1;
      setText(example.slice(0, shown));
      if (shown > 0) timer = window.setTimeout(step, DELETE_MS);
      else {
        deleting = false;
        next.current += 1;
        timer = window.setTimeout(step, GAP_MS);
      }
    };
    timer = window.setTimeout(step, GAP_MS);
    return () => {
      window.clearTimeout(timer);
      if (shown > 0) next.current += 1; // interrupted mid-example: resume with the next one
      setText(""); // start empty next time (a cleanup, not a render-time update)
    };
  }, [examples, paused]);

  return paused ? "" : text;
}
