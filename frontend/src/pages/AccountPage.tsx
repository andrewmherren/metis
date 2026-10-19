import { useAccount } from "../account";
import TwoStepSetup from "../components/TwoStepSetup";
import "../styles/account.css";

/** Account and security (TECH_SPEC D52): what's set up once and rarely changed, away from
 * the account menu. */
export default function AccountPage() {
  const account = useAccount();
  const me = account.me;

  if (!me) return <p className="muted">Loading…</p>;
  if (!me.signed_in) return <p className="muted">Sign in to see your account.</p>;

  return (
    <div className="account-page">
      <h1>Account and security</h1>
      <p className="muted">{me.email}</p>
      {account.twoStep && (
        <section className="card">
          <TwoStepSetup />
        </section>
      )}
    </div>
  );
}
