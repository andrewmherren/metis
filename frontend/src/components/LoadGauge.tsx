import { useEffect, useState } from "react";
import { Link } from "react-router";

import { api, type LoadReading } from "../api";
import "../styles/gauge.css";

const ABOUT =
  "Memory research suggests we can hold only a few new ideas at once, that spacing study " +
  "beats cramming, and that sleep is when new learning settles in. This gauge watches your " +
  "accuracy on ideas you'd already mastered, how quickly you start answering compared with " +
  "your usual, and how long you've studied today. It's a rule of thumb, never a limit.";

interface Props {
  refreshKey: unknown; // re-read the gauge whenever this changes (after each answer)
}

/**
 * The learning gauge (dev note #253, TECH_SPEC D26): how close the learner is to diminishing
 * returns, across all their maps. Green, then yellow from 75%, red at 100%. Advisory only.
 */
export default function LoadGauge({ refreshKey }: Props) {
  const [reading, setReading] = useState<LoadReading | null>(null);

  useEffect(() => {
    let current = true;
    api
      .load()
      .then((r) => current && setReading(r))
      .catch(() => undefined); // the gauge is a nicety; never get in the way of learning
    return () => {
      current = false;
    };
  }, [refreshKey]);

  if (!reading) return null;
  const percent = Math.round(reading.load);
  return (
    <div className={`load-gauge ${reading.zone}`}>
      <div className="load-row" title={ABOUT}>
        <strong>Learning load</strong>
        <span className="load-meter" aria-label={`Learning load: ${percent}%`}>
          {/* The gradient spans the whole bar; the fill reveals as much of it as is used. */}
          <span style={{ width: `${percent}%`, backgroundSize: `${10000 / Math.max(percent, 1)}% 100%` }} />
        </span>
        <span className="muted">{reading.reason}</span>
      </div>
      {reading.zone === "yellow" && (
        <p className="muted">
          Returns are starting to dip, so we'll mix in a quick refresher to reset your focus.{" "}
          <Link to="/">Or switch to another topic</Link>.
        </p>
      )}
      {reading.zone === "red" &&
        (reading.daily_low ? (
          <p>
            You've done a lot today. Sleep is when today's learning settles in, so this is a
            good place to stop until tomorrow.
          </p>
        ) : (
          <p>You're past the point of good returns: a 10-minute break will help more than pushing on.</p>
        ))}
    </div>
  );
}
