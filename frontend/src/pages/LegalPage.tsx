import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { api, type LegalDocument, type LegalSummary } from "../api";
import Markdown from "../components/legal/Markdown";
import { longDate } from "../lib/wording";
import "../styles/legal.css";

/** The terms, privacy policy and the rest (TECH_SPEC D67): open to anyone, signed in or not,
 * and while an agreement is pending. */
export function LegalIndexPage() {
  const [documents, setDocuments] = useState<LegalSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.legal().then(setDocuments, (err: Error) => setError(err.message));
  }, []);

  return (
    <div className="legal">
      <h1>Terms and privacy</h1>
      {error && <p className="error">{error}</p>}
      {documents && <DocumentList documents={documents} />}
    </div>
  );
}

/** Each document, newest version, linked to its page. */
export function DocumentList({ documents }: { documents: LegalSummary[] }) {
  return (
    <ul className="document-list">
      {documents.map((doc) => (
        <li key={doc.kind}>
          <Link to={`/legal/${doc.kind}`}>{doc.title}</Link>{" "}
          <span className="muted small">updated {longDate(doc.version)}</span>
        </li>
      ))}
    </ul>
  );
}

export function LegalDocumentPage() {
  const { kind = "" } = useParams();
  const [loaded, setLoaded] = useState<{ kind: string; doc: LegalDocument } | null>(null);
  const [error, setError] = useState<{ kind: string; message: string } | null>(null);

  useEffect(() => {
    api.legalDocument(kind).then(
      (doc) => setLoaded({ kind, doc }),
      (err: Error) => setError({ kind, message: err.message }),
    );
  }, [kind]);

  const navigate = useNavigate();
  // Back where you came from, if you came from somewhere in the app; else the list.
  const cameFromApp = ((window.history.state as { idx?: number } | null)?.idx ?? 0) > 0;
  const doc = loaded?.kind === kind ? loaded.doc : null;
  return (
    <article className="legal">
      <p className="small">
        {cameFromApp ? (
          <a
            href="/legal"
            onClick={(e) => {
              e.preventDefault();
              void navigate(-1);
            }}
          >
            ← Back
          </a>
        ) : (
          <Link to="/legal">← Terms and privacy</Link>
        )}
      </p>
      {error?.kind === kind && <p className="error">{error.message}</p>}
      {doc && (
        <>
          <h1>{doc.title}</h1>
          <p className="muted small">Updated {longDate(doc.version)}</p>
          <Markdown text={doc.text} />
        </>
      )}
    </article>
  );
}
