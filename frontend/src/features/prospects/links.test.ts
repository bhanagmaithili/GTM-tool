import { describe, expect, it } from "vitest";

import { gmailCompose, safeLinkedIn, telHref } from "./links";

describe("prospect links", () => {
  it("only links LinkedIn profiles on linkedin.com", () => {
    expect(safeLinkedIn("linkedin.com/in/pat")).toBe("https://linkedin.com/in/pat");
    expect(safeLinkedIn("https://www.linkedin.com/in/pat")).toBe("https://www.linkedin.com/in/pat");
    expect(safeLinkedIn("javascript:alert(1)")).toBeNull();
    expect(safeLinkedIn("https://linkedin.com.evil.example/in/pat")).toBeNull();
    expect(safeLinkedIn(null)).toBeNull();
  });

  it("builds dialable and compose links", () => {
    expect(telHref("+1 (512) 555-0134")).toBe("tel:+15125550134");
    expect(gmailCompose("ana@acme.com")).toContain("to=ana%40acme.com");
  });
});
