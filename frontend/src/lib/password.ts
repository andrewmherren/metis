/**
 * Changing your password, at the sign-in provider (TECH_SPEC D52). The app's server never
 * sees a password (D27): with Cognito, this page sends it straight to Cognito's own API,
 * authorized by the learner's access token; Keycloak has its own account pages.
 */
export type PasswordChange =
  | { kind: "here"; change: (previous: string, proposed: string) => Promise<void> }
  | { kind: "provider"; url: string };

const COGNITO_ERRORS: Record<string, string> = {
  NotAuthorizedException: "Your current password isn't right.",
  InvalidPasswordException: "The new password doesn't meet the rules: at least 10 characters.",
  LimitExceededException: "Too many tries. Wait a few minutes and try again.",
  PasswordHistoryPolicyViolationException: "Choose a password you haven't used before.",
};

export function passwordChange(
  provider: string,
  authority: string,
  token: () => string | undefined,
): PasswordChange | undefined {
  if (provider === "keycloak") return { kind: "provider", url: `${authority}/account` };
  if (provider !== "cognito") return undefined;
  // The issuer is https://cognito-idp.<region>.amazonaws.com/<pool>: the API is its origin.
  const endpoint = `${new URL(authority).origin}/`;
  return {
    kind: "here",
    change: async (previous, proposed) => {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/x-amz-json-1.1",
          "X-Amz-Target": "AWSCognitoIdentityProviderService.ChangePassword",
        },
        body: JSON.stringify({
          AccessToken: token(),
          PreviousPassword: previous,
          ProposedPassword: proposed,
        }),
      });
      if (!response.ok) {
        const error = (await response.json().catch(() => null)) as { __type?: string } | null;
        const kind = error?.__type?.split("#").pop() ?? "";
        throw new Error(COGNITO_ERRORS[kind] ?? "Your password couldn't be changed. Try again.");
      }
    },
  };
}
