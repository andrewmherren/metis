import { type FormEvent, useState } from "react";

import { api, type QuestionResult } from "../api";
import { useDraft } from "../hooks/useDraft";
import "../styles/ask.css";

/** Tangents get a one-line answer now and a full one when their concept comes up. */
export default function AskQuestion({ curriculumId }: { curriculumId: string }) {
  const [question, setQuestion] = useDraft(`ask:${curriculumId}`); // kept until sent (D66)
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<QuestionResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function ask(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setResult(await api.ask(curriculumId, question));
      setQuestion("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card ask">
      <form onSubmit={ask}>
        <label htmlFor="question">Curious about something else?</label>
        <div className="ask-row">
          <input
            id="question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask any question about this subject"
            disabled={busy}
          />
          <button type="submit" disabled={busy || !question.trim()}>
            {busy ? "Thinking…" : "Ask"}
          </button>
        </div>
      </form>
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="ask-result">
          <p>{result.short_answer}</p>
          <p className="muted small">
            {result.parked
              ? `We'll cover this properly in “${result.concept_title}”.`
              : `You've already learned this in “${result.concept_title}”.`}
          </p>
        </div>
      )}
    </section>
  );
}
