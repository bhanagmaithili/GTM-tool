import { describe, expect, it } from "vitest";

import { CORPUS } from "./corpus";
import { cleanMarkdown, sameWords } from "./markdownClean";
import { roundTrip } from "./richMarkdown";

type Verdict = "exact" | "formatting" | "changed";
const judge = (md: string): { verdict: Verdict; out: string } => {
  const out = roundTrip(md);
  if (out === md) return { verdict: "exact", out };
  return { verdict: sameWords(out) === sameWords(md) ? "formatting" : "changed", out };
};
const verdicts = Object.fromEntries(CORPUS.map(({ id, md }) => [id, judge(md)]));

describe("the production editor wrapper, round trip over the spike's 34 real-shaped bodies", () => {
  it("keeps the words in all but the two known cases (the spike's classes: 23 exact, 9 formatting only, 2 changed)", () => {
    const count = (v: Verdict) => Object.values(verdicts).filter((x) => x.verdict === v).length;
    expect(CORPUS).toHaveLength(34);
    expect(count("exact")).toBe(23);
    expect(count("formatting")).toBe(9);
    expect(count("changed")).toBe(2);
  });

  it("the two changed cases are raw HTML (dropped) and a loose list (merged into one list)", () => {
    const changed = Object.entries(verdicts).filter(([, v]) => v.verdict === "changed").map(([id]) => id).sort();
    expect(changed).toEqual(["html-ish", "loose-list"]);
  });

  it("[S:fact:id] source markers survive, un-escaped", () => {
    expect(verdicts["source-markers"].out).toBe("Setup takes two weeks [S:fact:123]. We run 65 agents [S:fact:77][S:fact:78].");
    expect(verdicts["table-cell-marks"].out).toContain("[S:fact:9]");
  });

  it("ampersands, brackets, underscores and placeholders are written as typed (nothing Framer would show as a backslash or an entity)", () => {
    for (const id of ["ampersand-entities", "special-chars", "placeholders"]) expect(verdicts[id].out).not.toMatch(/&amp;|&lt;|&gt;|\\_|\\\[/);
    expect(verdicts["placeholders"].out).toBe("Hello {{customer_name}}, meet {{rep_name}} at {{event_date}}.");
  });

  it("a bare address stays a bare address, and a titled link keeps its title", () => {
    expect(verdicts["link-titled"].out).toContain("or https://beacon.li/x.");
    expect(verdicts["link-titled"].out).toContain('[our guide](https://beacon.li/guide "The guide")');
  });

  it("tables keep their Source column and an escaped pipe inside a cell", () => {
    expect(sameWords(verdicts["table-source-col"].out)).toBe(sameWords(CORPUS.find((c) => c.id === "table-source-col")!.md));
    expect(verdicts["table-pipe-in-cell"].out).toContain("x \\| y");
  });

  it("a LinkedIn-style plain post keeps single line breaks and emoji", () => {
    expect(verdicts["plain-post-linebreaks"].out).toBe(CORPUS.find((c) => c.id === "plain-post-linebreaks")!.md);
  });

  it("a second pass changes nothing (saving twice is stable)", () => {
    for (const { id, md } of CORPUS) expect(sameWords(roundTrip(verdicts[id].out || md))).toBe(sameWords(verdicts[id].out));
  });
});

describe("cleanMarkdown (the save clean-up)", () => {
  it("undoes each escape the editor adds", () => {
    expect(cleanMarkdown("Q&amp;A &lt;3 &gt;")).toBe("Q&A <3 >");
    expect(cleanMarkdown("fact \\[S:fact:1\\] x")).toBe("fact [S:fact:1] x");
    expect(cleanMarkdown("file\\_name 2 \\* 3 \\[plain\\]")).toBe("file_name 2 * 3 [plain]");
    expect(cleanMarkdown("[https://a.example/x](https://a.example/x)")).toBe("https://a.example/x");
  });
  it("leaves a real link alone", () => {
    expect(cleanMarkdown("[guide](https://a.example/g)")).toBe("[guide](https://a.example/g)");
  });
});
