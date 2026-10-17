import { type FormEvent, useEffect, useState } from "react";
import { useLocation } from "react-router";

import { api } from "../api";
import { devContext } from "../devContext";

/**
 * Development only (DEV_NOTES_ENABLED): jot down odd behavior the moment it happens. The note
 * is saved with a snapshot of the app's state so it can be reviewed against the audit trail.
 */
export default function DevNoteButton() {
  const location = useLocation();
  const [enabled, setEnabled] = useState(false);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api
      .config()
      .then((config) => setEnabled(config.dev_notes_enabled))
      .catch(() => setEnabled(false));
  }, []);

  if (!enabled) return null;

  async function save(event: FormEvent) {
    event.preventDefault();
    const context = devContext();
    // The page decides which curriculum the note is about; stale context from a previous
    // page is only used if it belongs to the same curriculum.
    const pathId = location.pathname.match(/^\/learn\/([0-9a-f-]{36})/)?.[1] ?? null;
    const sameCurriculum = pathId !== null && context.curriculumId === pathId;
    try {
      await api.addDevNote({
        text,
        page: location.pathname,
        curriculum_id: pathId,
        lesson_id: sameCurriculum ? (context.lessonId ?? null) : null,
        client: { ...context, viewport: `${window.innerWidth}x${window.innerHeight}` },
      });
      setText("");
      setOpen(false);
      setStatus("Note saved");
    } catch (err) {
      setStatus((err as Error).message);
    }
    setTimeout(() => setStatus(null), 3000);
  }

  return (
    <div className="dev-note">
      {open && (
        <form className="card dev-note-panel" onSubmit={save}>
          <label htmlFor="dev-note">What looked odd?</label>
          <textarea
            id="dev-note"
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. it asked about shares even though I passed it"
            autoFocus
          />
          <div className="actions">
            <button type="submit" disabled={!text.trim()}>
              Save note
            </button>
            <button type="button" className="secondary" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {status && <p className="dev-note-status">{status}</p>}
      <button className="dev-note-toggle" onClick={() => setOpen(!open)} title="Dev note">
        🐞 Dev note
      </button>
    </div>
  );
}
