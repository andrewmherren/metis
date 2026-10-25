// Who's learning, for the whole app (TECH_SPEC D27). Sign-in is OpenID Connect through
// react-oidc-context (oidc-client-ts): the identity provider (Keycloak in dev, Cognito on AWS)
// hosts the sign-in pages, and the browser holds only the access token it sends to the API.
// Without sign-in configured, everyone is anonymous and the same context is provided.

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  OidcClient,
  UserManager,
  type UserManagerSettings,
  WebStorageStateStore,
} from "oidc-client-ts";
import { AuthProvider, useAuth } from "react-oidc-context";
import { useNavigate } from "react-router";

import {
  type AccountSettings,
  api,
  type AuthConfig,
  currentAccessToken,
  type Me,
  onAgreementNeeded,
  setAccessTokenSource,
} from "./api";
import { useSignInLimits } from "./hooks/useSignInLimits";
import { clearDrafts } from "./lib/drafts";
import { type PasswordChange, passwordChange } from "./lib/password";
import { forgetUsed, noteUsed, type SignedOutReason } from "./lib/session";
import { setThemeChoice, themeChoice } from "./theme";

export interface Account {
  canSignIn: boolean; // accounts are configured
  me: Me | null;
  refresh: () => Promise<void>;
  signIn: () => void;
  signUp: (email?: string) => void; // email: filled in on the form where the provider can
  signOut: () => void;
  saveSettings: (settings: Partial<AccountSettings>) => Promise<void>;
  twoStep: boolean; // learners can set up an authenticator app (Cognito; review S18)
  password?: PasswordChange; // where a signed-in learner changes theirs (TECH_SPEC D52)
  signedOut: SignedOutReason | null; // the app signed them out by itself (D75)
  dismissSignedOut: () => void;
}

const noop = () => undefined;
const AccountContext = createContext<Account>({
  canSignIn: false,
  me: null,
  refresh: async () => undefined,
  signIn: noop,
  signUp: noop,
  signOut: noop,
  saveSettings: async () => undefined,
  twoStep: false,
  signedOut: null,
  dismissSignedOut: noop,
});

export function useAccount(): Account {
  return useContext(AccountContext);
}

function oauthEndpoints(base: string) {
  return {
    authorization_endpoint: `${base}/oauth2/authorize`,
    token_endpoint: `${base}/oauth2/token`,
    userinfo_endpoint: `${base}/oauth2/userInfo`,
    revocation_endpoint: `${base}/oauth2/revoke`,
  };
}

/** Cognito's sign-up page takes the same request as its sign-in page, at /signup. The
 * request is made and remembered like any sign-in, so the callback completes it. */
async function cognitoSignUp(settings: UserManagerSettings, loginHint?: string) {
  const request = await new OidcClient(settings).createSigninRequest({
    request_type: "si:r",
    login_hint: loginHint,
  });
  window.location.assign(request.url.replace("/oauth2/authorize", "/signup"));
}

/** Loads the client config, then provides the account with or without sign-in. */
export function AccountProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<AuthConfig | null | undefined>(undefined);
  const navigate = useNavigate();

  useEffect(() => {
    api.config().then(
      (config) => setAuth(config.auth),
      () => setAuth(null), // the API is down: carry on anonymously
    );
  }, []);

  // Made here rather than by AuthProvider, so the app can renew the token itself
  // (useSignInLimits): the context's own signinSilent shows a loading state that blanks it.
  const manager = useMemo(
    () =>
      auth &&
      new UserManager({
        authority: auth.authority,
        client_id: auth.client_id,
        // Cognito's pages on our own domain (TECH_SPEC D46): its endpoints, whatever
        // discovery says.
        metadataSeed: auth.sign_in_url ? oauthEndpoints(auth.sign_in_url) : undefined,
        redirect_uri: `${window.location.origin}/auth/callback`,
        post_logout_redirect_uri: window.location.origin,
        // Cognito's own scope lets the app set up two-step sign-in for the learner's account
        // (and only theirs: the token authorizes it). Keycloak has no such scope.
        scope: `openid email profile${auth.two_step ? " aws.cognito.signin.user.admin" : ""}`,
        // Remember the sign-in across tabs and restarts, like the provider's own session
        // does. With per-tab storage, closing the tab made the app forget it was signed in
        // while the provider remembered, leaving no way to sign out or switch accounts.
        userStore: new WebStorageStateStore({ store: window.localStorage }),
        automaticSilentRenew: false, // useSignInLimits renews (D75)
      }),
    [auth],
  );

  if (auth === undefined) return null;
  if (!auth || !manager) return <Learner canSignIn={false}>{children}</Learner>;
  return (
    <AuthProvider
      userManager={manager}
      onSigninCallback={async (user) => {
        // Back from the sign-in page: bring over the anonymous maps, then tidy the URL. The
        // token comes from `user`: the context won't have it until the next render.
        const token = user?.access_token;
        setAccessTokenSource(() => token);
        noteUsed(Date.now(), true); // a new sign-in: the week unused starts again
        await api.signIn().catch(noop);
        navigate("/", { replace: true });
      }}
    >
      <SignedInLearner config={auth} manager={manager}>
        {children}
      </SignedInLearner>
    </AuthProvider>
  );
}

function SignedInLearner({
  children,
  config,
  manager,
}: {
  children: ReactNode;
  config: AuthConfig;
  manager: UserManager;
}) {
  const auth = useAuth();
  const token = auth.user?.access_token;
  // Requests carry the token from the first render that has it.
  setAccessTokenSource(() => token);
  const limits = useSignInLimits(manager, !!auth.user);
  const password = useMemo(
    () => passwordChange(config.provider, config.authority, currentAccessToken),
    [config.provider, config.authority],
  );

  if (auth.isLoading) return null; // don't load anything as the wrong learner
  return (
    <Learner
      canSignIn
      signIn={() => void auth.signinRedirect()}
      // Straight to the sign-up form, not the sign-in page (feedback note): Keycloak's with
      // prompt=create, Cognito's at its own address.
      signUp={(email) =>
        void (config.provider === "keycloak"
          ? auth.signinRedirect({ prompt: "create", login_hint: email })
          : cognitoSignUp(auth.settings, email).catch(() => auth.signinRedirect()))
      }
      signOut={() => {
        setAccessTokenSource(() => undefined);
        clearDrafts(); // a shared computer keeps nothing typed for the next person (D66)
        forgetUsed();
        if (config.logout_url) {
          // Cognito names no end_session_endpoint for discovery to find (TECH_SPEC D41).
          const back = encodeURIComponent(window.location.origin);
          const to = `${config.logout_url}?client_id=${config.client_id}&logout_uri=${back}`;
          void auth.removeUser().then(() => window.location.assign(to));
        } else {
          void auth.signoutRedirect();
        }
      }}
      identity={token}
      twoStep={config.two_step ?? false}
      password={password}
      signedOut={limits.signedOut}
      dismissSignedOut={limits.dismiss}
    >
      {children}
    </Learner>
  );
}

function Learner({
  children,
  canSignIn,
  signIn = noop,
  signUp = noop,
  signOut = noop,
  identity,
  twoStep = false,
  password,
  signedOut = null,
  dismissSignedOut = noop,
}: {
  children: ReactNode;
  canSignIn: boolean;
  signIn?: () => void;
  signUp?: (email?: string) => void;
  signOut?: () => void;
  identity?: string; // changes when the learner signs in or out
  twoStep?: boolean;
  password?: PasswordChange;
  signedOut?: SignedOutReason | null;
  dismissSignedOut?: () => void;
}) {
  const [me, setMe] = useState<Me | null>(null);

  const applyMe = useCallback((loaded: Me | null) => {
    setMe(loaded);
    // A saved learner's theme follows them across devices.
    if (loaded?.saved && loaded.settings.theme !== themeChoice()) {
      setThemeChoice(loaded.settings.theme);
    }
  }, []);

  const refresh = useCallback(async () => {
    applyMe(await api.me().catch(() => null));
  }, [applyMe]);

  useEffect(() => {
    api.me().then(applyMe, () => applyMe(null));
  }, [identity, applyMe]);

  // The terms changed while the app was open (TECH_SPEC D67): the API refused, so reload,
  // and the agreement screen comes up with the new versions.
  useEffect(() => onAgreementNeeded(() => void refresh()), [refresh]);

  const saveSettings = useCallback(async (settings: Partial<AccountSettings>) => {
    if (settings.theme) setThemeChoice(settings.theme); // at once, saved or not
    // Saved for a learner; a visitor (no maps yet) is refused, and keeps it in this browser.
    const saved = await api.updateMe(settings).catch(() => null);
    if (saved) setMe(saved);
  }, []);

  const value = useMemo(
    () => ({
      canSignIn,
      me,
      refresh,
      signIn,
      signUp,
      signOut,
      saveSettings,
      twoStep,
      password,
      signedOut,
      dismissSignedOut,
    }),
    [
      canSignIn,
      me,
      refresh,
      signIn,
      signUp,
      signOut,
      saveSettings,
      twoStep,
      password,
      signedOut,
      dismissSignedOut,
    ],
  );
  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}
