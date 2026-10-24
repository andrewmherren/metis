import { useAccount } from "../account";
import type { SignedOutReason } from "../lib/session";

const WHY: Record<SignedOutReason, string> = {
  idle: "You were signed out after a week away.",
  too_old: "You were signed out: a sign-in lasts two weeks.",
  ended: "Your sign-in ended.",
};

/** When the app signed the learner out by itself (TECH_SPEC D75), why, and a way back. */
export default function SignedOutBanner() {
  const { signedOut, signIn, dismissSignedOut } = useAccount();
  if (!signedOut) return null;
  return (
    <div className="updating-banner" role="status">
      {WHY[signedOut]}{" "}
      <button type="button" className="link" onClick={signIn}>
        Sign in again
      </button>
      <button
        type="button"
        className="link"
        aria-label="Dismiss"
        title="Dismiss"
        onClick={dismissSignedOut}
      >
        ×
      </button>
    </div>
  );
}
