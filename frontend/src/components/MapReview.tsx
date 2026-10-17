import { useState } from "react";
import { useNavigate } from "react-router";

import { api, type Curriculum } from "../api";

interface Props {
  curriculum: Curriculum;
  onApproved: (curriculum: Curriculum) => void;
}

/** The "lay of the land": the whole map, in learning order, before any teaching starts. */
export default function MapReview({ curriculum, onApproved }: Props) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h1>Your map of {curriculum.topic}</h1>
      <p className="muted">
        Here's everything we'll cover, in the order you'll learn it. Each idea builds only on the
        ones before it.
      </p>
      <ol className="map-list">
        {curriculum.concepts.map((c) => (
          <li key={c.key}>
            <strong>{c.title}</strong>
            <p>{c.summary}</p>
            <p className="muted small">
              {c.prerequisites.length > 0 &&
                `Builds on: ${c.prerequisites.map((p) => titles.get(p)).join(", ")}. `}
              {c.why_it_matters}
            </p>
          </li>
        ))}
      </ol>
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button
          disabled={busy}
          onClick={() => run(async () => onApproved(await api.approve(curriculum.id)))}
        >
          Looks good, start learning
        </button>
        <button
          className="secondary"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api.deleteCurriculum(curriculum.id);
              navigate("/");
            })
          }
        >
          Discard
        </button>
      </div>
    </div>
  );
}
