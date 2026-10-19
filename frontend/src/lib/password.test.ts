import { afterEach, describe, expect, it, vi } from "vitest";

import { passwordChange } from "./password";

const ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_ABC";

afterEach(() => vi.unstubAllGlobals());

describe("passwordChange", () => {
  it("sends Cognito the change itself, with the learner's token", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const how = passwordChange("cognito", ISSUER, () => "token-1");
    if (how?.kind !== "here") throw new Error("expected a change made here");

    await how.change("old-password", "new-password");
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://cognito-idp.us-east-1.amazonaws.com/");
    expect(new Headers(init.headers).get("X-Amz-Target")).toBe(
      "AWSCognitoIdentityProviderService.ChangePassword",
    );
    expect(JSON.parse(init.body as string)).toEqual({
      AccessToken: "token-1",
      PreviousPassword: "old-password",
      ProposedPassword: "new-password",
    });
  });

  it("says plainly what went wrong", async () => {
    const refused = { __type: "NotAuthorizedException", message: "Incorrect username or password." };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(refused, { status: 400 })));
    const how = passwordChange("cognito", ISSUER, () => "token-1");
    if (how?.kind !== "here") throw new Error("expected a change made here");
    await expect(how.change("wrong", "new-password")).rejects.toThrow(
      "Your current password isn't right.",
    );
  });

  it("sends Keycloak users to its own account pages", () => {
    expect(passwordChange("keycloak", "http://localhost:8080/realms/teacher", () => "t")).toEqual({
      kind: "provider",
      url: "http://localhost:8080/realms/teacher/account",
    });
  });
});
