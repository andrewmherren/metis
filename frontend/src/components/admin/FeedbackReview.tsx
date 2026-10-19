import { useCallback, useEffect, useMemo, useState } from "react";

import { api, type FeedbackNote, type FeedbackSender, type TimelineEvent } from "../../api";

const NAMELESS = "__nameless__"; // notes sent without full context name no one (D29)

/** Notes one after another, oldest first: read, look at the trail, mark done, next. */
export default function FeedbackReview() {
  const [notes, setNotes] = useState<FeedbackNote[] | null>(null);
  const [senders, setSenders] = useState<FeedbackSender[]>([]);
  const [sender, setSender] = useState("");
  const [includeResolved, setIncludeResolved] = useState(false);
  const [index, setIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const filter = useMemo(
    () => ({
      includeResolved,
      learnerId: sender && sender !== NAMELESS ? sender : undefined,
      anonymousOnly: sender === NAMELESS,
    }),
    [includeResolved, sender],
  );
  const fetchNotes = useCallback(() => api.admin.feedback(filter), [filter]);

  // Notes as files to hand to Claude (TECH_SPEC D47, D49), saved in the repository's
  // feedback/ folder (git-ignored). The safe export has only what the app recorded, so
  // nothing in it can instruct Claude; Claude then lists the ids it needs in full (read that
  // file before handing it on) and the ids that are dealt with, to resolve here.
  const [ids, setIds] = useState("");
  const [claudeStatus, setClaudeStatus] = useState<string | null>(null);
  const idList = useMemo(() => parseIds(ids), [ids]);

  async function download(exported: Promise<{ filename: string; markdown: string }>) {
    try {
      const { filename, markdown } = await exported;
      const url = URL.createObjectURL(new Blob([markdown], { type: "text/markdown" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function resolveIds() {
    try {
      const { ids: done } = await api.admin.resolveMany(idList);
      const missing = idList.filter((id) => !done.includes(id));
      setClaudeStatus(
        `Resolved ${done.length} note${done.length === 1 ? "" : "s"}` +
          (missing.length ? `; no note ${missing.join(", ")}.` : "."),
      );
      setIds("");
      show(await fetchNotes());
    } catch (err) {
      setClaudeStatus((err as Error).message);
    }
  }

  const show = useCallback((loaded: FeedbackNote[]) => {
    setNotes(loaded);
    setIndex((i) => Math.min(i, Math.max(loaded.length - 1, 0)));
  }, []);

  useEffect(() => {
    let live = true;
    fetchNotes().then(
      (loaded) => live && show(loaded),
      (err: Error) => live && setError(err.message),
    );
    return () => {
      live = false;
    };
  }, [fetchNotes, show]);
  useEffect(() => {
    api.admin.feedbackSenders().then(setSenders, () => setSenders([]));
  }, []);

  const note = notes?.[index];

  async function setResolved(resolved: boolean) {
    if (!note) return;
    await api.admin.resolve(note.id, resolved);
    show(await fetchNotes()); // a resolved note leaves the open list; the next one moves up
  }

  return (
    <section className="card">
      <div className="admin-toolbar">
        <label>
          From{" "}
          <select value={sender} onChange={(e) => (setSender(e.target.value), setIndex(0))}>
            <option value="">everyone</option>
            <option value={NAMELESS}>no identity shared</option>
            {senders.map((s) => (
              <option key={s.learner_id} value={s.learner_id}>
                {s.email ?? s.learner_id} ({s.notes})
              </option>
            ))}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={includeResolved}
            onChange={(e) => (setIncludeResolved(e.target.checked), setIndex(0))}
          />{" "}
          include resolved
        </label>
        <span className="muted small">
          {notes ? (notes.length ? `${index + 1} of ${notes.length}` : "No notes") : "Loading…"}
        </span>
        <button
          type="button"
          className="secondary"
          disabled={!notes?.length}
          onClick={() => void download(api.admin.exportFeedback(filter))}
          title="These notes as one Markdown file for Claude, with only what the app recorded: no note text, nothing anyone typed"
        >
          Safe export
        </button>
      </div>
      <div className="admin-toolbar">
        <label>
          Note ids{" "}
          <input
            value={ids}
            onChange={(e) => setIds(e.target.value)}
            placeholder="e.g. 3, 5, 9"
            aria-describedby="note-ids-help"
          />
        </label>
        <button
          type="button"
          className="secondary"
          disabled={!idList.length || idList.length > MAX_FULL_NOTES}
          onClick={() => void download(api.admin.exportFullFeedback(idList))}
          title="These notes with everything: what learners and the model wrote. Read it before handing it to Claude."
        >
          Full export
        </button>
        <button
          type="button"
          className="secondary"
          disabled={!idList.length}
          onClick={() => void resolveIds()}
        >
          Resolve these
        </button>
      </div>
      <p id="note-ids-help" className="muted small">
        {claudeStatus ??
          `Paste the ids Claude lists: to export in full (up to ${MAX_FULL_NOTES}; read the file first), or to resolve.`}
      </p>
      {error && <p className="error">{error}</p>}

      {note && (
        <>
          <div className="admin-note">
            <p className="muted small">
              #{note.id} · {new Date(note.created_at).toLocaleString()} · {note.page} ·{" "}
              {note.context_level} context
              {note.learner_email ? ` · ${note.learner_email}` : ""}
              {note.resolved ? " · resolved" : ""}
            </p>
            <p className="admin-note-text">{note.text}</p>
          </div>
          <div className="actions">
            <button type="button" className="secondary" disabled={index === 0} onClick={() => setIndex(index - 1)}>
              ← Previous
            </button>
            {note.resolved ? (
              <button type="button" className="secondary" onClick={() => setResolved(false)}>
                Reopen
              </button>
            ) : (
              <button type="button" onClick={() => setResolved(true)}>
                Mark resolved{notes && index < notes.length - 1 ? " & next" : ""}
              </button>
            )}
            <button
              type="button"
              className="secondary"
              disabled={!notes || index >= notes.length - 1}
              onClick={() => setIndex(index + 1)}
            >
              Next →
            </button>
          </div>
          {Object.keys(note.context).length > 0 && (
            <details>
              <summary className="small">What was on screen</summary>
              <pre className="admin-json">{JSON.stringify(note.context, null, 2)}</pre>
            </details>
          )}
          {note.context_level === "full" && <Timeline key={note.id} noteId={note.id} />}
        </>
      )}
    </section>
  );
}

/** The audit trail in the minutes before a full-context note. */
function Timeline({ noteId }: { noteId: number }) {
  const [events, setEvents] = useState<TimelineEvent[] | null>(null);
  useEffect(() => {
    api.admin.timeline(noteId).then(setEvents, () => setEvents([]));
  }, [noteId]);
  if (!events) return <p className="muted small">Loading the timeline…</p>;
  return (
    <details>
      <summary className="small">What the app did before it ({events.length} events)</summary>
      <ol className="admin-timeline">
        {events.map((event, i) => (
          <li key={i}>
            <span className="muted small">
              {new Date(event.occurred_at).toLocaleTimeString()} · {event.kind}
              {event.duration_ms !== null ? ` · ${event.duration_ms} ms` : ""}
            </span>
            <div>{event.summary}</div>
            {Object.keys(event.data).length > 0 && (
              <pre className="admin-json">{JSON.stringify(event.data, null, 2)}</pre>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}

const MAX_FULL_NOTES = 50; // the backend's limit (app/admin/export.py)

/** Note ids from whatever was pasted: "3, 5, 9", a CSV column, one per line. */
export function parseIds(text: string): number[] {
  const ids = text.split(/[^0-9]+/).filter(Boolean).map(Number);
  return [...new Set(ids)].filter((id) => Number.isSafeInteger(id) && id > 0);
}
