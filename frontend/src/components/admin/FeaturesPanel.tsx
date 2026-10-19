import { useEffect, useState } from "react";

import { api, type FeatureFlag, type Group } from "../../api";

const MODES = [
  { value: "off", title: "Off" },
  { value: "everyone", title: "Everyone" },
  { value: "groups", title: "Some groups" },
] as const;

/** Feature flags (TECH_SPEC D56): each feature on for everyone signed in, for some groups,
 * or off. New features start on for the Admin group only. Admin tools never depend on these. */
export default function FeaturesPanel() {
  const [flags, setFlags] = useState<FeatureFlag[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.admin.features().then(setFlags, (e: Error) => setStatus(e.message));
    api.admin.groups().then(setGroups, () => setGroups([]));
  }, []);

  async function save(flag: FeatureFlag, mode: string, groupIds: string[]) {
    try {
      setFlags(await api.admin.setFeature(flag.key, mode, groupIds));
      setStatus(`Saved "${flag.label}".`);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <section className="card">
      {status && <p className="muted small">{status}</p>}
      {flags.map((flag) => (
        <fieldset key={flag.key} className="admin-group">
          <legend>{flag.label}</legend>
          <p className="muted small">{flag.description}</p>
          <div className="admin-toolbar" role="radiogroup" aria-label={`${flag.label}: who has it`}>
            {MODES.map((mode) => (
              <label key={mode.value}>
                <input
                  type="radio"
                  name={`flag-${flag.key}`}
                  checked={flag.mode === mode.value}
                  onChange={() => void save(flag, mode.value, flag.groups)}
                />{" "}
                {mode.title}
              </label>
            ))}
          </div>
          {flag.mode === "groups" && (
            <div className="admin-toolbar">
              {groups.map((group) => (
                <label key={group.id} className="small">
                  <input
                    type="checkbox"
                    checked={flag.groups.includes(group.id)}
                    onChange={(e) =>
                      void save(
                        flag,
                        "groups",
                        e.target.checked
                          ? [...flag.groups, group.id]
                          : flag.groups.filter((g) => g !== group.id),
                      )
                    }
                  />{" "}
                  {group.name}
                </label>
              ))}
            </div>
          )}
        </fieldset>
      ))}
    </section>
  );
}
