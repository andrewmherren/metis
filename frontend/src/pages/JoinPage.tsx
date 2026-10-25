import { useEffect, useRef } from "react";
import { Navigate, useSearchParams } from "react-router";

import { useAccount } from "../account";

/** Where an invite's "Join" button lands: straight to the sign-up form, with the invited
 * address filled in where the sign-in service can. Already signed in, or no accounts here
 * (local development): the start page. */
export default function JoinPage() {
  const [params] = useSearchParams();
  const account = useAccount();
  const started = useRef(false); // StrictMode runs effects twice; go to the form once
  const goToForm = account.canSignIn && account.me !== null && !account.me.signed_in;

  useEffect(() => {
    if (!goToForm || started.current) return;
    started.current = true;
    account.signUp(params.get("email") ?? undefined);
  }, [goToForm, account, params]);

  if (!account.canSignIn || account.me?.signed_in) return <Navigate to="/" replace />;
  return <p className="muted">Taking you to sign-up…</p>;
}
