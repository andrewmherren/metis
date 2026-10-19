// Wording for the personal-information question (TECH_SPEC D62). The server says what it
// found (backend app/privacy/scanners.py, Kind); this says it the way a learner would.

import type { components } from "../generated/api";

export type PersonalKind = components["schemas"]["Kind"];
export type Where = components["schemas"]["NotSentRequest"]["where"];

const NAMES: Record<PersonalKind, [string, string]> = {
  // [with an article, short]
  email: ["an email address", "email address"],
  phone: ["a phone number", "phone number"],
  card: ["a card number", "card number"],
  government_id: ["an ID number", "ID number"],
  bank_account: ["a bank account number", "bank account number"],
  ip_address: ["an IP address", "IP address"],
  login: ["a password or key", "password"],
  name: ["a name", "name"],
  address: ["an address", "address"],
};

/** "an email address", "an email address and a phone number", "a, b and c". */
export function describe(kinds: PersonalKind[]): string {
  const words = kinds.map((k) => NAMES[k]?.[0] ?? "personal information");
  if (words.length <= 1) return words[0] ?? "personal information";
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** The button that takes it out: "Send without the email address", or "without them". */
export function withoutLabel(kinds: PersonalKind[]): string {
  return kinds.length === 1 ? `Send without the ${NAMES[kinds[0]]?.[1] ?? "item"}` : "Send without them";
}

/** Who reads it next, for the question's second line. */
export function audience(where: Where): string {
  return where === "feedback"
    ? "Notes are read by the people who run this app."
    : "Messages go to an AI service, run by another company, to be answered.";
}
