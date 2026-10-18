import { useEffect, useState } from "react";

import { api, type Usage } from "../../api";

type Tally = Usage["by_task"][number];

/** What the models cost, and how much the app is used. */
export default function UsagePanel() {
  const [days, setDays] = useState(7);
  const [usage, setUsage] = useState<Usage | null>(null);
  useEffect(() => {
    api.admin.usage(days).then(setUsage, () => setUsage(null));
  }, [days]);

  return (
    <section className="card">
      <div className="admin-toolbar">
        <label>
          Last{" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[1, 7, 30, 90].map((d) => (
              <option key={d} value={d}>
                {d === 1 ? "day" : `${d} days`}
              </option>
            ))}
          </select>
        </label>
      </div>
      {usage && (
        <>
          <div className="admin-stats">
            <Stat label="Model spend" value={`$${usage.cost_usd.toFixed(2)}`} />
            <Stat label="Model calls" value={usage.calls} />
            <Stat label="Web searches" value={usage.web_searches} />
            <Stat label="Lessons finished" value={usage.lessons_finished} />
            <Stat label="Maps made" value={usage.maps_created} />
            <Stat label="New learners" value={usage.new_learners} />
            <Stat label="Accounts" value={usage.accounts} />
            <Stat label="Anonymous learners" value={usage.anonymous_learners} />
          </div>
          <div className="admin-tables">
            <Table title="By day" rows={usage.by_day} />
            <Table title="By task" rows={usage.by_task} />
            <Table title="By model" rows={usage.by_model} />
            <Table title="By profile" rows={usage.by_profile} />
            <Table title="Top learners" rows={usage.top_learners} />
          </div>
        </>
      )}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="admin-stat">
      <span className="muted small">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Table({ title, rows }: { title: string; rows: Tally[] }) {
  return (
    <table className="admin-table">
      <caption>{title}</caption>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key}>
            <td>{row.key}</td>
            <td className="num">${row.cost_usd.toFixed(3)}</td>
            <td className="num muted">{row.calls}</td>
          </tr>
        ))}
        {rows.length === 0 && (
          <tr>
            <td className="muted">none</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}
