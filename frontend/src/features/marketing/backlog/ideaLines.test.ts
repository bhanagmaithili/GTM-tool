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
  it("shows an address once, named by its site", () => {
    const e = [{ source: "article", ref: "https://www.beacon.li/blog/x" }, { source: "article", ref: "https://www.beacon.li/blog/x" }];
    expect(evidenceLinks(e)).toEqual([{ href: "https://www.beacon.li/blog/x", label: "beacon.li", title: undefined }]);
  });
  it("adds a real title after the site, and never a description snippet or the raw type", () => {
    const e = [
      { source: "article", ref: "https://www.a.com/x", excerpt: "A long description of the page that is only a note and must never become the label", title: "Why delivery teams lose margin" },
      { source: "competitor_page", ref: "https://b.org/y", excerpt: "Rival's implementation page note" },
    ];
    const labels = evidenceLinks(e).map((l) => l.label);
    expect(labels).toEqual(["a.com · Why delivery teams lose margin", "b.org"]);
    expect(labels.join("")).not.toMatch(/…|\.\.\./);
  });
  it("numbers a repeated name", () => {
    const e = [{ ref: "https://a.com/1" }, { ref: "https://a.com/2" }];
    expect(evidenceLinks(e).map((l) => l.label)).toEqual(["a.com", "a.com (2)"]);
  });
  it("skips entries without a web address", () => {
    expect(evidenceLinks([{ source: "secondary_queries", excerpt: "a; b" }, { source: "x", ref: "ai_answers" }])).toEqual([]);
  });
});
