import { describe, expect, it } from "vitest";
import { isExternalHref, safeHref } from "./safeHref";

describe("safeHref", () => {
  it.each([
    "javascript:alert(document.domain)",
    "JavaScript:alert(1)",
    "  javascript:alert(1)",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "\u0001javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
  ])("drops %j", (value) => {
    expect(safeHref(value)).toBeUndefined();
  });

  it.each([
    ["https://www.linkedin.com/in/jane", "https://www.linkedin.com/in/jane"],
    ["http://example.com", "http://example.com"],
    ["mailto:jane@acme.com", "mailto:jane@acme.com"],
    ["tel:+15551234567", "tel:+15551234567"],
    ["linkedin.com/in/jane", "https://linkedin.com/in/jane"],
    ["//cdn.example.com/a", "https://cdn.example.com/a"],
    ["www.example.com:8080/path", "https://www.example.com:8080/path"],
    ["/pipeline?deal=1", "/pipeline?deal=1"],
  ])("keeps %j", (value, expected) => {
    expect(safeHref(value)).toBe(expected);
  });

  it.each([null, undefined, "", "   "])("returns undefined for %j", (value) => {
    expect(safeHref(value)).toBeUndefined();
  });
});

describe("isExternalHref", () => {
  it("is true only for absolute web URLs", () => {
    expect(isExternalHref("https://x.com")).toBe(true);
    expect(isExternalHref("http://x.com")).toBe(true);
    expect(isExternalHref("mailto:a@b.c")).toBe(false);
    expect(isExternalHref("/pipeline")).toBe(false);
    expect(isExternalHref(undefined)).toBe(false);
  });
});
