import { describe, expect, it } from "vitest";
import { parseEmailList } from "./emailList";

describe("parseEmailList", () => {
  it("keeps every address of a comma-and-space separated list", () => {
    expect(parseEmailList("a@x.com, b@y.com")).toEqual({ emails: ["a@x.com", "b@y.com"], invalid: [] });
  });

  it("accepts semicolons, spaces and new lines and drops duplicates", () => {
    expect(parseEmailList("a@x.com;b@y.com\nc@z.co  A@x.com,").emails).toEqual(["a@x.com", "b@y.com", "c@z.co"]);
  });

  it("reports entries that are not emails", () => {
    expect(parseEmailList("a@x.com, bob, c@, @d.com, e@f")).toEqual({
      emails: ["a@x.com"],
      invalid: ["bob", "c@", "@d.com", "e@f"],
    });
  });

  it("treats an empty box as no recipients", () => {
    expect(parseEmailList("  , ")).toEqual({ emails: [], invalid: [] });
  });
});
