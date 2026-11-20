import { describe, expect, it } from "vitest";

import { scopeFromUrl } from "./scopeFromUrl";

describe("scopeFromUrl", () => {
  it("opens the same tab for scope=approving and tab=to_approve", () => {
    expect(scopeFromUrl(new URLSearchParams("scope=approving"))).toBe("approving");
    expect(scopeFromUrl(new URLSearchParams("tab=to_approve"))).toBe("approving");
  });
  it("maps the other queue names and falls back to Waiting on me", () => {
    expect(scopeFromUrl(new URLSearchParams("tab=ready_to_make_live"))).toBe("ready");
    expect(scopeFromUrl(new URLSearchParams("tab=my_drafts"))).toBe("authored");
    expect(scopeFromUrl(new URLSearchParams("tab=nonsense"))).toBe("mine");
    expect(scopeFromUrl(new URLSearchParams(""))).toBe("mine");
  });
});
