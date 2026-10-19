import { useState } from "react";
import { useNavigate } from "react-router";

import { api, type BranchMode, type Curriculum } from "../api";
import BranchModePicker from "./BranchModePicker";
import ConceptMap from "./graph/ConceptMap";
import { useDevOptions } from "../lib/devOptions";
import { mapName } from "../lib/wording";

interface Props {
  curriculum: Curriculum;
  onApproved: (curriculum: Curriculum, assess: boolean) => void;
}

/** The "lay of the land": the whole map before any teaching starts. */
export default function MapReview({ curriculum, onApproved }: Props) {
  const navigate = useNavigate();
  const [mode, setMode] = useState<BranchMode>("branch");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { graphView } = useDevOptions();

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
      <h1 title={curriculum.topic}>Your map: {mapName(curriculum)}</h1>
      <p className="muted">
        The foundations are at the bottom; ideas build upward into branches. Hover over any idea
        to see what it's about. Once you start, you can click any idea to begin there.
      </p>
      <ConceptMap
        concepts={curriculum.concepts}
        height={460}
        view={graphView} // the learner's graph style (D63)
      />

      <h2>How should we choose your path?</h2>
      <BranchModePicker value={mode} onChange={setMode} />

      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button
          disabled={busy}
          onClick={() => run(async () => onApproved(await api.approve(curriculum.id, mode), true))}
          title="A few questions so you don't start with what you already know"
        >
          Start with a brief assessment
        </button>
        <button
          className="secondary"
          disabled={busy}
          onClick={() => run(async () => onApproved(await api.approve(curriculum.id, mode), false))}
        >
          Start from the beginning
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
