import type { Group } from "../../api";

/** Which groups someone is in (TECH_SPEC D55): a folded list of checkboxes, showing the
 * chosen names when closed. The Admin group is left out: it has its own control. */
export default function GroupPicker({
  groups,
  chosen,
  onChange,
}: {
  groups: Group[];
  chosen: string[];
  onChange: (ids: string[]) => void;
}) {
  const choosable = groups.filter((g) => !g.builtin);
  if (!choosable.length) return <span className="muted small">No groups yet</span>;
  const names = choosable.filter((g) => chosen.includes(g.id)).map((g) => g.name);

  function toggle(id: string, on: boolean) {
    onChange(on ? [...chosen, id] : chosen.filter((g) => g !== id));
  }

  return (
    <details className="group-picker">
      <summary className="small">{names.length ? names.join(", ") : "No groups"}</summary>
      <div className="group-picker-list">
        {choosable.map((group) => (
          <label key={group.id} className="small">
            <input
              type="checkbox"
              checked={chosen.includes(group.id)}
              onChange={(e) => toggle(group.id, e.target.checked)}
            />{" "}
            {group.name}
          </label>
        ))}
      </div>
    </details>
  );
}
