import { type ReactNode, useEffect, useState } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { api, type Engagement } from "../../api";
import { change, growthWord, minutes, percent, shortDay } from "../../lib/engagement";

// Theme colours, so the charts follow light and dark (styles/base.css).
const MAIN = "var(--accent)";
const SECOND = "var(--node-learning)";
const THIRD = "var(--refresh)";
const LOST = "var(--error)";
const SOFT = "var(--accent-soft)";
const GRID = "var(--border)";
const AXIS = { fontSize: 12, fill: "var(--muted)" };
const GROWTH_ORDER = ["New", "Kept", "Returning", "Lost"]; // as the bars stack
const TOOLTIP = {
  contentStyle: { background: "var(--surface)", border: "1px solid var(--border)" },
  labelStyle: { color: "var(--text)" },
};

/** How the app is used, in aggregate (TECH_SPEC D70): are more people using it, do they
 * come back, for how long, and did a release change that. The admins' own use isn't
 * counted, and nothing here is about one person. */
export default function EngagementPanel() {
  const [days, setDays] = useState(90);
  const [report, setReport] = useState<Engagement | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.admin.engagement(days).then(
      (loaded) => {
        setReport(loaded);
        setError(null);
      },
      (err: Error) => setError(err.message),
    );
  }, [days]);

  return (
    <section className="card engagement">
      <div className="admin-toolbar">
        <label>
          Last{" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[30, 90, 180, 365].map((d) => (
              <option key={d} value={d}>
                {d} days
              </option>
            ))}
          </select>
        </label>
        {report && (
          <span className="muted small">
            Days in {report.time_zone}. Admins aren't counted. Dashed lines are releases.
          </span>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {report && <Report report={report} />}
    </section>
  );
}

function Report({ report }: { report: Engagement }) {
  const h = report.headline;
  const releases = report.releases;
  const days = report.days.map((p) => ({
    ...p,
    label: shortDay(p.day) + (p.partial ? " (so far)" : ""),
    stickinessPct: p.stickiness === null ? null : Math.round(p.stickiness * 100),
    band: p.low_minutes === null ? null : [p.low_minutes, p.high_minutes],
  }));
  const weeks = report.weeks.map((w) => ({
    ...w,
    label: shortDay(w.start) + (w.partial ? " (so far)" : ""),
    lostBelow: -w.lost, // drawn below the line
    activatedPct: w.activated === null ? null : Math.round(w.activated * 100),
  }));

  return (
    <>
      <div className="admin-stats">
        <Stat
          label="Active per day"
          value={h.daily_active.toFixed(1)}
          now={h.daily_active}
          before={h.daily_active_before}
          hint="Average over the last 7 full days, against the 7 before"
        />
        <Stat
          label="Active this week"
          value={h.weekly_active}
          now={h.weekly_active}
          before={h.weekly_active_before}
          hint="Learners who used it in the last 7 full days"
        />
        <Stat
          label="Active this month"
          value={h.monthly_active}
          now={h.monthly_active}
          before={h.monthly_active_before}
          hint="Learners who used it in the last 28 full days, against the 28 before"
        />
        <Stat
          label="Stickiness"
          value={percent(h.stickiness)}
          hint="Of this month's learners, the share here on an average day (DAU / MAU). Often 10–20%; the trend matters more than the number."
        />
        <Stat
          label="Time per active learner"
          value={minutes(h.median_minutes)}
          now={h.median_minutes ?? 0}
          before={h.median_minutes_before ?? 0}
          hint="Median minutes a day, last 7 full days"
        />
        <Stat
          label="Quick ratio"
          value={h.quick_ratio === null ? "–" : h.quick_ratio.toFixed(2)}
          hint={`(New + returning) ÷ lost, last full week: ${growthWord(h.quick_ratio)}. Above 1 the active base grows.`}
        />
      </div>

      <Chart
        title="Active learners"
        explain="Each day: who used it that day, in the 7 days up to it, and in the 28. Lines rising together mean growth; the daily line rising alone means the same people coming more often."
      >
        <LineChart data={days}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} minTickGap={24} />
          <YAxis tick={AXIS} allowDecimals={false} width={36} />
          <Tooltip {...TOOLTIP} />
          <Legend />
          <Releases releases={releases} />
          <Line name="That day" dataKey="active" stroke={MAIN} dot={false} />
          <Line name="7 days" dataKey="weekly" stroke={SECOND} dot={false} />
          <Line name="28 days" dataKey="monthly" stroke={THIRD} dot={false} />
        </LineChart>
      </Chart>

      <Chart
        title="Gained and lost, week by week"
        explain="This week's learners: new, kept from last week, or back after a gap. Below the line: last week's who didn't come back (counted once the week is over). Growing while the bars above outweigh the bar below."
      >
        <BarChart data={weeks} stackOffset="sign">
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} />
          <YAxis tick={AXIS} allowDecimals={false} width={36} />
          <Tooltip {...TOOLTIP} formatter={(value) => Math.abs(Number(value))} />
          <Legend itemSorter={(item) => GROWTH_ORDER.indexOf(String(item.value))} />
          <ReferenceLine y={0} stroke="var(--muted)" />
          <Bar name="New" dataKey="new" stackId="w" fill={MAIN} />
          <Bar name="Kept" dataKey="retained" stackId="w" fill={SECOND} />
          <Bar name="Returning" dataKey="returning" stackId="w" fill={THIRD} />
          <Bar name="Lost" dataKey="lostBelow" stackId="w" fill={LOST} />
        </BarChart>
      </Chart>

      <Chart
        title="Minutes per active learner"
        explain="The line is the median day; the band covers the middle 90% of learners (5th to 95th percentile). Time is skewed by a few heavy users, so an average would mislead."
      >
        <ComposedChart data={days}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} minTickGap={24} />
          <YAxis tick={AXIS} width={36} />
          <Tooltip
            {...TOOLTIP}
            formatter={(value) =>
              Array.isArray(value)
                ? `${minutes(Number(value[0]))} to ${minutes(Number(value[1]))}`
                : minutes(Number(value))
            }
          />
          <Legend />
          <Releases releases={releases} />
          <Area
            name="Middle 90%"
            dataKey="band"
            stroke={MAIN}
            strokeOpacity={0.2}
            fill={SOFT}
            connectNulls
          />
          <Line name="Median" dataKey="median_minutes" stroke={MAIN} dot={false} connectNulls />
        </ComposedChart>
      </Chart>

      <Chart
        title="Stickiness"
        explain="Of the last 28 days' learners, the share here that day. Rising means it's becoming a habit."
      >
        <LineChart data={days}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} minTickGap={24} />
          <YAxis tick={AXIS} unit="%" width={44} />
          <Tooltip {...TOOLTIP} formatter={(value) => `${value}%`} />
          <Releases releases={releases} />
          <Line name="Stickiness" dataKey="stickinessPct" stroke={MAIN} dot={false} />
        </LineChart>
      </Chart>

      <Chart
        title="New learners' first week, and lessons"
        explain="Bars: of each week's new learners, the share who finished a lesson in their first 7 days (shown once those days are over). Line: lessons finished per active learner that week."
      >
        <ComposedChart data={weeks}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={AXIS} />
          <YAxis yAxisId="pct" tick={AXIS} unit="%" width={44} domain={[0, 100]} />
          <YAxis yAxisId="lessons" orientation="right" tick={AXIS} width={36} />
          <Tooltip {...TOOLTIP} />
          <Legend />
          <Bar yAxisId="pct" name="Finished a lesson (%)" dataKey="activatedPct" fill={MAIN} />
          <Line
            yAxisId="lessons"
            name="Lessons per active learner"
            dataKey="lessons_per_active"
            stroke={THIRD}
            dot
          />
        </ComposedChart>
      </Chart>

      <Chart
        title="Days of the week"
        explain="Average learners on each weekday, and the median minutes they spent."
      >
        <BarChart data={report.weekdays}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="name" tick={AXIS} />
          <YAxis yAxisId="people" tick={AXIS} width={36} />
          <YAxis yAxisId="minutes" orientation="right" tick={AXIS} width={36} />
          <Tooltip {...TOOLTIP} />
          <Legend />
          <Bar yAxisId="people" name="Learners" dataKey="average_active" fill={MAIN} />
          <Bar yAxisId="minutes" name="Median minutes" dataKey="median_minutes" fill={SECOND} />
        </BarChart>
      </Chart>

      <Retention report={report} />
    </>
  );
}

/** A figure, with how it moved since the period before. */
function Stat({
  label,
  value,
  hint,
  now,
  before,
}: {
  label: string;
  value: string | number;
  hint: string;
  now?: number;
  before?: number;
}) {
  const moved = now === undefined || before === undefined ? null : change(now, before);
  return (
    <div className="admin-stat" title={hint}>
      <span className="muted small">{label}</span>
      <strong>{value}</strong>
      {moved && <span className={`small change ${moved.direction}`}>{moved.text}</span>}
    </div>
  );
}

function Chart({
  title,
  explain,
  children,
}: {
  title: string;
  explain: string;
  children: ReactNode;
}) {
  return (
    <figure className="engagement-chart">
      <figcaption>
        <h3>{title}</h3>
        <p className="muted small">{explain}</p>
      </figcaption>
      <ResponsiveContainer width="100%" height={240}>
        {children as React.ReactElement}
      </ResponsiveContainer>
    </figure>
  );
}

/** Release markers: a dashed line on the day each build first started. */
function Releases({ releases }: { releases: Engagement["releases"] }) {
  return (
    <>
      {releases.map((release) => (
        <ReferenceLine
          key={release.version}
          x={shortDay(release.day)}
          stroke="var(--muted)"
          strokeDasharray="4 4"
          label={{ value: release.version.slice(0, 7), fontSize: 10, fill: "var(--muted)" }}
        />
      ))}
    </>
  );
}

/** Retention by the week learners first came: a table, shaded by how many stayed. */
function Retention({ report }: { report: Engagement }) {
  return (
    <figure className="engagement-chart">
      <figcaption>
        <h3>Do they come back?</h3>
        <p className="muted small">
          Learners grouped by the week they first used it, and the share active again 1, 2, 4
          and 8 weeks later. If the later columns level off rather than falling to zero, the
          people who stay, stay.
        </p>
      </figcaption>
      <div className="table-scroll">
        <table className="admin-table retention">
          <thead>
            <tr>
              <th>First week</th>
              <th className="num">Learners</th>
              {report.retention_weeks.map((w) => (
                <th key={w} className="num">
                  {w === 1 ? "1 week" : `${w} weeks`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {report.cohorts.map((cohort) => (
              <tr key={cohort.start}>
                <td>{shortDay(cohort.start)}</td>
                <td className="num">{cohort.size}</td>
                {cohort.retention.map((share, i) => (
                  <td
                    key={i}
                    className="num"
                    style={
                      share === null
                        ? undefined
                        : {
                            background: `color-mix(in srgb, var(--accent) ${Math.round(share * 60)}%, transparent)`,
                          }
                    }
                  >
                    {share === null ? "" : percent(share)}
                  </td>
                ))}
              </tr>
            ))}
            {report.cohorts.length === 0 && (
              <tr>
                <td className="muted" colSpan={2 + report.retention_weeks.length}>
                  No one yet
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
