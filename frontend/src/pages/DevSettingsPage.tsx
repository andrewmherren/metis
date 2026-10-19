import { useAccount } from "../account";
import DevSettings from "../components/DevSettings";
import "../styles/account.css";

/** Dev settings on a page of their own (TECH_SPEC D57), for those the flag is on for. */
export default function DevSettingsPage() {
  const me = useAccount().me;
  if (!me) return <p className="muted">Loading…</p>;
  if (!me.dev_options) return <p className="card">Dev settings aren't turned on for you.</p>;
  return (
    <div className="account-page">
      <h1>Dev settings</h1>
      <DevSettings options={me.dev_options} />
    </div>
  );
}
