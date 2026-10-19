import { describe as group, expect, it } from "vitest";

import { audience, describe, withoutLabel } from "./personalInfo";

group("personal-info wording", () => {
  it("lists what was found as a sentence", () => {
    expect(describe(["email"])).toBe("an email address");
    expect(describe(["email", "phone"])).toBe("an email address and a phone number");
    expect(describe(["card", "email", "phone"])).toBe(
      "a card number, an email address and a phone number",
    );
  });

  it("names the one thing the button takes out", () => {
    expect(withoutLabel(["email"])).toBe("Send without the email address");
    expect(withoutLabel(["email", "name"])).toBe("Send without them");
  });

  it("says who reads it next", () => {
    expect(audience("feedback")).toMatch(/people who run this app/);
    expect(audience("lesson")).toMatch(/AI service/);
  });
});
