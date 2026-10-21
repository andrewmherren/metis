import { useEffect, useRef, useState } from "react";

import { api, type LegalDocument } from "../../api";
import { longDate } from "../../lib/wording";
import Markdown from "./Markdown";

/** A link to a legal document that opens it over the page, so reading it before agreeing
 * doesn't lose your place (TECH_SPEC D67): a page of its own, on a phone, left you to find
 * your way back. Opened in a new tab (middle click), it's the document's own page. */
export function ReaderLink({ kind, title }: { kind: string; title: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <a
        href={`/legal/${kind}`}
        onClick={(e) => {
          if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
          e.preventDefault();
          setOpen(true);
        }}
      >
        {title}
      </a>
      {open && <DocumentReader first={kind} onClose={() => setOpen(false)} />}
    </>
  );
}

/** The document in a dialog, and any it links to ("← Back" steps back through them). */
function DocumentReader({ first, onClose }: { first: string; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [trail, setTrail] = useState([first]);
  const kind = trail[trail.length - 1];
  const [doc, setDoc] = useState<LegalDocument | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  useEffect(() => {
    api.legalDocument(kind).then(
      (loaded) => {
        setDoc(loaded);
        setError(null);
        dialogRef.current?.querySelector(".reader-text")?.scrollTo(0, 0);
      },
      (err: Error) => setError(err.message),
    );
  }, [kind]);

  return (
    <dialog
      ref={dialogRef}
      className="card document-reader"
      aria-label={doc?.title ?? "Document"}
      onClose={onClose}
    >
      <div className="reader-text legal">
        {error && <p className="error">{error}</p>}
        {doc && (
          <>
            <h1>{doc.title}</h1>
            <p className="muted small">Updated {longDate(doc.version)}</p>
            <Markdown text={doc.text} openDocument={(next) => setTrail([...trail, next])} />
          </>
        )}
      </div>
      <div className="reader-actions">
        {trail.length > 1 && (
          <button type="button" className="secondary" onClick={() => setTrail(trail.slice(0, -1))}>
            ← Back
          </button>
        )}
        <button type="button" onClick={() => dialogRef.current?.close()}>
          Back to the agreement
        </button>
      </div>
    </dialog>
  );
}
