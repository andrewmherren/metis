import { type FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { api, type Share } from "../api";

/** Share a course by email, and the offers of it not answered yet (TECH_SPEC D60). */
export function ShareCourse({ courseId, name }: { courseId: string; name: string }) {
  const [shares, setShares] = useState<Share[]>([]);
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  const load = () => api.courseShares(courseId).then(setShares, () => setShares([]));
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per course
  }, [courseId]);

  async function share(event: FormEvent) {
    event.preventDefault();
    try {
      const sent = await api.shareCourse(courseId, email);
      setStatus(
        `Shared with ${sent.email}. They'll find a copy under "Shared with you" on My courses, ` +
          "with none of your progress.",
      );
      setEmail("");
      await load();
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  async function withdraw(id: string) {
    await api.withdrawShare(id).catch((e: Error) => setStatus(e.message));
    await load();
  }

  return (
    <div className="course-share">
      <form className="admin-toolbar" onSubmit={share}>
        <input
          type="email"
          aria-label={`Email to share ${name} with`}
          placeholder="friend@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <button type="submit">Share a copy</button>
      </form>
      {/* The email says who it's from (TECH_SPEC D74); the privacy policy says so too. */}
      <p className="muted small">The email tells them it's from you, with your email address.</p>
      {status && <p className="muted small">{status}</p>}
      {shares.length > 0 && (
        <ul className="small course-share-list">
          {shares.map((s) => (
            <li key={s.id}>
              Waiting for {s.email}{" "}
              <button type="button" className="link small" onClick={() => void withdraw(s.id)}>
                Withdraw
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Courses others shared with this learner: accept for a copy of their own, or decline. */
export function SharedWithYou() {
  const navigate = useNavigate();
  const [shares, setShares] = useState<Share[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.sharedWithMe().then(setShares, () => setShares([]));
  }, []);

  async function accept(id: string) {
    try {
      const copy = await api.acceptShare(id);
      navigate(`/learn/${copy.id}`);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function decline(id: string) {
    await api.declineShare(id).catch((e: Error) => setError(e.message));
    setShares((current) => current.filter((s) => s.id !== id));
  }

  if (!shares.length) return null;
  return (
    <section className="card shared-with-you">
      <h2>Shared with you</h2>
      {shares.map((s) => (
        <div key={s.id} className="shared-offer">
          <div>
            <strong>{s.title}</strong>
            <p className="muted small">
              From {s.from_email ?? "someone"} · {s.ideas} ideas. Accepting gives you your own copy
              of the map to review, with none of their progress.
            </p>
          </div>
          <div className="actions">
            <button type="button" onClick={() => void accept(s.id)}>
              Accept
            </button>
            <button type="button" className="secondary" onClick={() => void decline(s.id)}>
              Decline
            </button>
          </div>
        </div>
      ))}
      {error && <p className="error">{error}</p>}
    </section>
  );
}
