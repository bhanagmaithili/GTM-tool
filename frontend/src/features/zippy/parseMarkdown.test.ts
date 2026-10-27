import { describe, expect, it } from "vitest";

import { parseInline, parseMarkdown, plainText } from "./parseMarkdown";

describe("parseMarkdown", () => {
  it("reads the shapes Zippy writes", () => {
    const blocks = parseMarkdown("**Acme** is in POC.\n\n- one\n- two\n\n1. first\n\n| Deal | Value |\n|---|---|\n| A | 5 |\n\n### Next");
    expect(blocks.map((b) => b.kind)).toEqual(["p", "ul", "ol", "table", "h"]);
    expect(blocks[3]).toMatchObject({ kind: "table", rows: [[[{ kind: "text", text: "A" }], [{ kind: "text", text: "5" }]]] });
  });

  it("keeps links, and leaves snake_case and stray asterisks alone", () => {
    expect(parseInline("[Acme – Beacon](/deals/1) in poc_wip at 3*4")).toEqual([
      { kind: "link", href: "/deals/1", children: [{ kind: "text", text: "Acme – Beacon" }] },
      { kind: "text", text: " in poc_wip at 3*4" },
    ]);
    expect(parseInline("_really_ **now**")).toEqual([
      { kind: "italic", children: [{ kind: "text", text: "really" }] },
      { kind: "text", text: " " },
      { kind: "bold", children: [{ kind: "text", text: "now" }] },
    ]);
  });

  it("copies without the markup", () => {
    expect(plainText("**Acme**: [deal](/deals/1) `x`")).toBe("Acme: deal x");
  });
});
