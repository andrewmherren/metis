import { useState } from "react";

import { api, type Curriculum } from "../api";
import BranchModePicker from "./BranchModePicker";

interface Props {
  curriculum: Curriculum;
  onChanged: () => void;
}

/** Curriculum settings: how branches are chosen (and, later, refreshing the curriculum). */
export default function SettingsFlyout({ curriculum, onChanged }: Props) {
  const [open, setOpen] = useState(false);

  return (
    <div className="settings">
      <button className="secondary" onClick={() => setOpen(!open)} aria-expanded={open}>
        ⚙ Settings
      </button>
      {open && (
        <div className="flyout card">
          <h2>Choosing your path</h2>
          <BranchModePicker
            value={curriculum.branch_mode}
            onChange={async (mode) => {
              await api.updateSettings(curriculum.id, mode);
              onChanged();
            }}
          />
          <p className="muted small">You can always click any idea on the map to go there.</p>
          <button className="secondary" disabled title="Coming soon">
            Refresh curriculum (coming soon)
          </button>
        </div>
      )}
    </div>
  );
}
