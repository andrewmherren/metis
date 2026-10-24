import { useCallback, useEffect, useRef, useState } from "react";
import type { User, UserManager } from "oidc-client-ts";

import { onSignInExpired, setAccessTokenSource } from "../api";
import { clearDrafts } from "../lib/drafts";
import { forgetUsed, lastUsed, noteUsed, sessionEnd, type SignedOutReason } from "../lib/session";

// Renew a token about to expire, not only an expired one. More than the library's 60 s
// expiring notice, so the notice always leads to a renewal.
const RENEW_BEFORE_S = 120;
const RETRY_AFTER_MS = 1500; // another tab may be renewing with the same refresh token
const SIGNS_OF_USE = ["pointerdown", "keydown", "touchstart"] as const;

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function signedInAt(user: User): number | null {
  const at = user.profile.auth_time;
  return typeof at === "number" ? at * 1000 : null;
}

/**
 * Keeps the sign-in going while it may, and ends it when it may not (TECH_SPEC D75).
 *
 * - Renews the 5-minute token itself, before it expires and whenever the app comes back to
 *   the front. The library's own renewal only runs on a timer that a reload loses: a phone
 *   reloading a tab it had put to sleep came back with an expired token and no renewal,
 *   and the learner looked signed out.
 * - Signs out after 7 days unused or 14 days since signing in, revoking the refresh token,
 *   and says why.
 */
export function useSignInLimits(manager: UserManager, signedIn: boolean) {
  const [signedOut, setSignedOut] = useState<SignedOutReason | null>(null);
  const renewing = useRef<Promise<void> | null>(null);

  const end = useCallback(
    async (reason: SignedOutReason) => {
      setAccessTokenSource(() => undefined);
      forgetUsed();
      if (reason === "idle") clearDrafts(); // left a week: perhaps on a shared computer
      await manager.revokeTokens(["refresh_token"]).catch(() => undefined);
      await manager.removeUser();
      setSignedOut(reason);
    },
    [manager],
  );

  const renew = useCallback(() => {
    renewing.current ??= (async () => {
      try {
        await manager.signinSilent();
      } catch {
        await wait(RETRY_AFTER_MS);
        // Reads the stored sign-in again: another tab's renewal, if that's what failed this.
        await manager.signinSilent().catch(() => end("ended"));
      } finally {
        renewing.current = null;
      }
    })();
    return renewing.current;
  }, [manager, end]);

  // On opening, on coming back to the front, on signing in, and before each renewal.
  const check = useCallback(
    async (user: User | null, opened: boolean) => {
      if (!user) return;
      const now = Date.now();
      const reason = sessionEnd({ now, lastUsed: lastUsed(), signedInAt: signedInAt(user) });
      if (reason) return end(reason);
      if (opened) noteUsed(now); // opening the app, or coming back to it, is using it
      if ((user.expires_in ?? 0) < RENEW_BEFORE_S) await renew();
    },
    [end, renew],
  );

  // A refusal with a fresh token means the API ended the sign-in (its 14 days); with an old
  // one, it just needs renewing.
  const refused = useCallback(async () => {
    const user = await manager.getUser();
    if (!user) return;
    if ((user.expires_in ?? 0) < RENEW_BEFORE_S) return renew();
    const reason = sessionEnd({ now: Date.now(), lastUsed: null, signedInAt: signedInAt(user) });
    await end(reason ?? "ended");
  }, [manager, end, renew]);

  useEffect(() => {
    if (!signedIn) return;
    const examine = (opened: boolean) => void manager.getUser().then((u) => check(u, opened));
    examine(true);
    const onShow = () => document.visibilityState === "visible" && examine(true);
    const used = () => noteUsed();
    document.addEventListener("visibilitychange", onShow);
    SIGNS_OF_USE.forEach((name) =>
      window.addEventListener(name, used, { passive: true, capture: true }),
    );
    // Every few minutes: an open tab nobody uses for a week ends too, before a click renews it.
    const stopExpiring = manager.events.addAccessTokenExpiring(() => examine(false));
    const stopRefused = onSignInExpired(() => void refused());
    return () => {
      document.removeEventListener("visibilitychange", onShow);
      SIGNS_OF_USE.forEach((name) => window.removeEventListener(name, used, true));
      stopExpiring();
      stopRefused();
    };
  }, [signedIn, manager, check, refused]);

  const dismiss = useCallback(() => setSignedOut(null), []);
  return { signedOut, dismiss };
}
