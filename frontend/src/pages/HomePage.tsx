import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";

import { useAccount } from "../account";
import BrainCanvas from "../components/BrainCanvas";
import { ReaderLink } from "../components/legal/DocumentReader";
import { api, ApiError, type CurriculumSummary } from "../api";
import { useTypewriter } from "../lib/typewriter";
import { mapName } from "../lib/wording";
import "../styles/home.css";
import "../styles/legal.css";

// Typed into the empty topic box, one after another, to show what people can ask for.
const EXAMPLES = [
  "Teach me about stock investing",
  "I want to learn how AI works",
  "What are the basics of cooking?",
  "How do I start a small business?",
];

// Short on purpose (TECH_SPEC D37, 2026-10-18): a long, detailed topic makes the map chase
// details. The backend still accepts up to MAX_TOPIC_LENGTH (1,000).
const MAX_TOPIC = 300;

const STATUS_NOTES: Record<CurriculumSummary["status"], string> = {
  generating: "Building map…",
  draft: "Map ready to review",
  active: "",
  failed: "Map couldn't be built",
};

export default function HomePage() {
  const navigate = useNavigate();
  const [topic, setTopic] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [atLimit, setAtLimit] = useState(false); // the plan's map limit (TECH_SPEC D27)
  const account = useAccount();
  const [curricula, setCurricula] = useState<CurriculumSummary[]>([]);
  const [focused, setFocused] = useState(false);
  // Invite only (TECH_SPEC D38): why this learner can't start yet, if they can't.
  const closed = account.me?.may_use === false; // unknown (still loading): open
  const closedReason = !closed
    ? null
    : account.me?.locked
      ? `Your account is locked. If you think that's a mistake, ${
          account.me.contact_email
            ? `email ${account.me.contact_email}`
            : "contact whoever runs this app"
        }.`
      : !account.me?.signed_in
        ? "We're invite only right now. Have an invite? Log in or create an account with the email it went to."
      : !account.me.email_verified
        ? "Confirm your email (account menu, top right) to use your invite."
        : "We're invite only right now. Check back soon.";
  // A visitor agrees to the terms before their first map, when the app first keeps
  // something of theirs (TECH_SPEC D67). A learner who has agreed has nothing to tick.
  const toAgree = account.me && !account.me.saved ? account.me.agreements_needed : [];
  const [agreed, setAgreed] = useState(false);
  // Paused while the learner is in the box, or once they've typed something of their own.
  const example = useTypewriter(EXAMPLES, focused || topic.length > 0);

  useEffect(() => {
    api.listCurricula().then(setCurricula).catch(() => setCurricula([]));
  }, []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!topic.trim()) return;
    setCreating(true);
    setError(null);
    try {
      if (toAgree.length > 0) {
        await api.agree(Object.fromEntries(toAgree.map((doc) => [doc.kind, doc.version])));
        await account.refresh(); // agreed: now a learner, with nothing more to agree to
      }
      // Returns at once; the map is built in the background and grows on the next page.
      const curriculum = await api.createCurriculum(topic);
      void account.refresh(); // a visitor is now a learner (or has one more map)
      navigate(`/learn/${curriculum.id}`);
    } catch (err) {
      setError((err as Error).message);
      setAtLimit(err instanceof ApiError && err.code === "map_limit_anonymous");
      if (err instanceof ApiError && err.code === "agreement_out_of_date") {
        setAgreed(false); // a document changed meanwhile: the box asks again, with the new one
        void account.refresh();
      }
      setCreating(false);
    }
  }

  return (
    <div className="home">
      <section className="start">
        <BrainCanvas className="brain" />
        <h1>What do you want to learn?</h1>
        <p className="muted">
          You'll get a map of the whole subject first. Then learn it one small idea at a time,
          starting wherever you like.
        </p>
        <form onSubmit={create} className="topic-form">
          {/* Room to say what you're after, not just a subject (learner feedback). Enter starts;
              Shift+Enter is a new line. */}
          <textarea
            aria-label="Topic"
            rows={1}
            placeholder={example}
            value={topic}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            maxLength={MAX_TOPIC}
            onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
            disabled={creating || closed}
            title={closedReason ?? undefined}
          />
          <button
            type="submit"
            disabled={creating || !topic.trim() || closed || (toAgree.length > 0 && !agreed)}
            title={closedReason ?? undefined}
          >
            {creating ? "Starting…" : "Start"}
          </button>
        </form>
        {topic.length > MAX_TOPIC * 0.8 && (
          <p className="muted small">
            {topic.length} of {MAX_TOPIC} characters
          </p>
        )}
        {toAgree.length > 0 && !closed && (
          <label className="agree-check topic-agree small">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            <span>
              I agree to the{" "}
              {toAgree.map((doc, i) => (
                <span key={doc.kind}>
                  {i > 0 && (i === toAgree.length - 1 ? " and " : ", ")}
                  <ReaderLink kind={doc.kind} title={doc.title} />
                </span>
              ))}
              , and I'm 18 or older and in the United States.
            </span>
          </label>
        )}
        {/* No lawful basis for health and other special-category data (GDPR gap G7, D62). */}
        <p className="muted small topic-privacy">
          Please don't include personal details, such as health information, in topics or
          answers.
        </p>
        {closedReason && <p className="note small invite-note">{closedReason}</p>}
        {error && <p className="error">{error}</p>}
        {atLimit && account.canSignIn && !account.me?.signed_in && (
          <button type="button" onClick={() => account.signUp()}>
            Create a free account
          </button>
        )}
      </section>

      {account.me?.signed_in && curricula.length > 0 && (
        <p className="home-courses-link">
          <Link to="/courses">📚 Continue one of your courses</Link>
        </p>
      )}
      {!account.me?.signed_in && curricula.length > 0 && (
        <section className="card">
          <h2>Your subjects</h2>
          <ul className="subject-list">
            {curricula.map((c) => (
              <li key={c.id}>
                <Link to={`/learn/${c.id}`} title={c.topic}>
                  {mapName(c)}
                </Link>
                <span className="muted">{STATUS_NOTES[c.status]}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
