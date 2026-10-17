import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";

import { api, type CurriculumSummary } from "../api";

export default function HomePage() {
  const navigate = useNavigate();
  const [topic, setTopic] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [curricula, setCurricula] = useState<CurriculumSummary[]>([]);

  useEffect(() => {
    api.listCurricula().then(setCurricula).catch(() => setCurricula([]));
  }, []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!topic.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const curriculum = await api.createCurriculum(topic);
      navigate(`/learn/${curriculum.id}`);
    } catch (err) {
      setError((err as Error).message);
      setCreating(false);
    }
  }

  return (
    <div className="home">
      <section className="card hero">
        <h1>What do you want to learn?</h1>
        <p className="muted">
          You'll get a map of the subject first, then learn it one small idea at a time, in an
          order that builds on what you already know.
        </p>
        <form onSubmit={create} className="topic-form">
          <input
            aria-label="Topic"
            placeholder="e.g. stock investing, how vaccines work, music theory"
            value={topic}
            maxLength={200}
            onChange={(e) => setTopic(e.target.value)}
            disabled={creating}
          />
          <button type="submit" disabled={creating || !topic.trim()}>
            {creating ? "Mapping it out…" : "Start"}
          </button>
        </form>
        {creating && (
          <p className="muted">Building your map of “{topic}”. This can take up to a minute.</p>
        )}
        {error && <p className="error">{error}</p>}
      </section>

      {curricula.length > 0 && (
        <section className="card">
          <h2>Your subjects</h2>
          <ul className="subject-list">
            {curricula.map((c) => (
              <li key={c.id}>
                <Link to={`/learn/${c.id}`}>{c.topic}</Link>
                <span className="muted">{c.status === "draft" ? "Map not approved yet" : ""}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
