import { describe, expect, it } from "vitest";
import { evaluatePasswordRules } from "@/components/auth/PasswordChecklist";

describe("evaluatePasswordRules", () => {
  it("flags short, simple, or email-matching passwords and starts at zero checks when blank", () => {
    const empty = evaluatePasswordRules("", "alice@example.com", "");
    expect(empty.metCount).toBe(0);
    expect(empty.allMet).toBe(false);

    const weak = evaluatePasswordRules("short", "alice@example.com", "short");
    expect(weak.allMet).toBe(false);

    const emailMatch = evaluatePasswordRules(
      "AlicePass1!",
      "AlicePass1!@example.com",
      "AlicePass1!"
    );
    expect(emailMatch.rules.some((r) => r.label.includes("email") && !r.met)).toBe(true);
  });

  it("passes strong matching passwords", () => {
    const strong = evaluatePasswordRules("StrongPass9!", "alice@example.com", "StrongPass9!");
    expect(strong.allMet).toBe(true);
    expect(strong.metCount).toBe(strong.total);
  });
});
