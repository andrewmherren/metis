import { useAccount } from "../../account";
import { useDevOptions } from "../../lib/devOptions";

/** Alternatives to try before choosing one (feedback #8). Kept in this browser only. */
export default function DevOptionsPanel() {
  const account = useAccount();
  const [options, update] = useDevOptions(Boolean(account.me?.is_admin));
  return (
    <section className="card">
      <fieldset className="admin-group">
        <legend>Map view</legend>
        <label className="admin-knob">
          <input
            type="radio"
            name="map-view"
            checked={options.mapView === "fit"}
            onChange={() => update({ mapView: "fit" })}
          />{" "}
          <strong>Whole map</strong>
          <span className="muted small"> Fit everything in the panel (the default).</span>
        </label>
        <label className="admin-knob">
          <input
            type="radio"
            name="map-view"
            checked={options.mapView === "focus"}
            onChange={() => update({ mapView: "focus" })}
          />{" "}
          <strong>Follow my place</strong>
          <span className="muted small">
            {" "}
            Center on the current idea, zoomed in to read the labels; the rest of the map can
            fall outside the panel.
          </span>
        </label>
      </fieldset>
      <p className="muted small">
        These apply in this browser, for admins only, so alternatives can be compared before
        one becomes the default.
      </p>
    </section>
  );
}
