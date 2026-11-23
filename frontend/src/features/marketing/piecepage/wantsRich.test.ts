import { describe, expect, it } from "vitest";

import { wantsRich } from "./wantsRich";

const piece = (more: Record<string, unknown>) => ({ kind: "article", channel: "Blog articles", new_flow: true, rich_editor: true, editor: null, ...more });

describe("which editor opens", () => {
  it("the newsletter keeps the full rich editor, like a blog", () => {
    expect(wantsRich(piece({ kind: "newsletter", channel: "Newsletter" }))).toBe(true);
    expect(wantsRich(piece({ kind: "article" }))).toBe(true);
  });
  it("LinkedIn and founder posts stay plain unless a person chose Rich text", () => {
    expect(wantsRich(piece({ kind: "post", channel: "LinkedIn company page" }))).toBe(false);
    expect(wantsRich(piece({ kind: "founder_post", channel: "Founder and leader posts" }))).toBe(false);
    expect(wantsRich(piece({ kind: "post", channel: "LinkedIn company page", editor: "rich" }))).toBe(true);
  });
  it("a person's Plain choice and an old-flow piece are never rich", () => {
    expect(wantsRich(piece({ editor: "plain", rich_editor: false }))).toBe(false);
    expect(wantsRich(piece({ new_flow: false }))).toBe(false);
  });
});
