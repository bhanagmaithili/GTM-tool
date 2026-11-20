import { describe, expect, it } from "vitest";

import { acceptedLine, evidenceLinks } from "./backlog";

const counters = (o: Partial<{ suggested: number; ever_accepted: number; ever_rejected: number; accept_rate: number | null }>) => ({ suggested: 0, accepted: 0, scheduled: 0, done: 0, rejected: 0, ever_accepted: 0, ever_rejected: 0, accept_rate: null, ...o });

describe("acceptedLine", () => {
  it("says the decided ones apart from the ones still waiting", () => {
    expect(acceptedLine(counters({ ever_accepted: 4, accept_rate: 1 }), 12)).toBe("4 of 4 decided were accepted; 12 still to review");
  });
  it("leaves out the waiting part when nothing waits", () => {
    expect(acceptedLine(counters({ ever_accepted: 3, ever_rejected: 1, accept_rate: 0.75 }), 0)).toBe("3 of 4 decided were accepted");
  });
  it("handles nothing decided", () => {
    expect(acceptedLine(counters({ suggested: 5 }), 5)).toBe("None decided yet; 5 still to review");
    expect(acceptedLine(counters({}), 0)).toBe("No suggestion decided yet");
  });
});

describe("evidenceLinks", () => {
  it("shows an address once", () => {
    const e = [{ source: "article", ref: "https://a.com/x" }, { source: "article", ref: "https://a.com/x" }];
    expect(evidenceLinks(e)).toEqual([{ href: "https://a.com/x", label: "a.com", title: undefined }]);
  });
  it("never names a link by the raw type: two links of one type read differently", () => {
    const e = [
      { source: "article", ref: "https://www.a.com/x", excerpt: "Why delivery teams lose margin on manual tasks" },
      { source: "article", ref: "https://b.org/y" },
      { source: "competitor_page", ref: "https://c.io/p", excerpt: "Rival's implementation page" },
    ];
    expect(evidenceLinks(e).map((l) => l.label)).toEqual(["Why delivery teams lose margin on manual tasks", "b.org", "Rival's implementation page"]);
  });
  it("keeps a readable source name and numbers a repeated name", () => {
    const e = [{ source: "Search Console", ref: "https://a.com/1" }, { source: "Search Console", ref: "https://a.com/2" }];
    expect(evidenceLinks(e).map((l) => l.label)).toEqual(["Search Console", "Search Console (2)"]);
  });
  it("cuts a long note at a word end", () => {
    const [l] = evidenceLinks([{ source: "article", ref: "https://a.com/x", excerpt: "A very long note about how teams cut configuration effort by automating the repeated tasks" }]);
    expect(l.label.endsWith("…")).toBe(true);
    expect(l.label.length).toBeLessThanOrEqual(49);
    expect(l.label).not.toMatch(/\s…$/);
  });
  it("skips entries without a web address", () => {
    expect(evidenceLinks([{ source: "secondary_queries", excerpt: "a; b" }, { source: "x", ref: "ai_answers" }])).toEqual([]);
  });
});
