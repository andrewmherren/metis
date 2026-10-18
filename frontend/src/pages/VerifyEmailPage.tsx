import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { useAccount } from "../account";
import { api } from "../api";

/** Where the link in a verification email lands (TECH_SPEC D38). */
export default function VerifyEmailPage() {
  const [params] = useSearchParams();
  const account = useAccount();
  const [state, setState] = useState<"checking" | "done" | string>("checking");
  const sent = useRef(false); // StrictMode runs effects twice; the link works once

  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    api
      .verifyEmail(params.get("token") ?? "")
      .then(() => {
        setState("done");
        void account.refresh();
      })
      .catch((err: Error) => setState(err.message));
  }, [params, account]);

  return (
    <div className="card home">
      {state === "checking" && <p className="muted">Confirming your email…</p>}
      {state === "done" && (
        <>
          <h1>Your email is confirmed</h1>
          <p>
            Thanks! <Link to="/">Back to the start</Link>
          </p>
        </>
      )}
      {state !== "checking" && state !== "done" && <p className="error">{state}</p>}
    </div>
  );
}
