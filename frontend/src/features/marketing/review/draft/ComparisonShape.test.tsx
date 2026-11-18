import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "./DraftTabs";
import { bulletsOf, dayOf, parseDraft, serializeDraft, tableOf } from "./parseDraft";

const A = "cf18c5c9-d81b-4330-8d6c-f70f4081ef5b";
// Data's read of the real Comparison draft (piece 13477663): the keys and the shapes of its values, redacted.
const CMP = {
  meta_title: "Beacon vs PSA software | Beacon", meta_description: "How Beacon compares with PSA software.", slug: "beacon-vs-psa-software", h1: "Beacon vs PSA software",
  answer_first: "Beacon executes implementation work; a PSA tool tracks it.",
  summary_table: [
    { criterion: "Primary role", beacon: "Execute implementation work; complement existing project-management tools.", other: "Not stated publicly", source_url: "" },
    { criterion: "Work automated", beacon: `Configuration tasks completed about 85% faster with Beacon agents. [S:fact:${A}]`, other: "Not stated publicly", source_url: "" },
  ],
  when_to_choose_other: "Keep evaluating your PSA software when your immediate need is the work it already supports.",
  when_to_choose_beacon: "Evaluate Beacon when your team wants to address the execution of implementation work.",
  use_together: "Keep your project tool; Beacon does the implementation work it tracks.",
  sections: [{ h2: "How the two differ", body_md: 'Read [how to manage configuration dependencies](https://www.beacon.li/blog/how-to-manage "asset_id: a6a57739-1") first.' }],
  faq: [{ q: "Do I replace my PSA tool?", a: "No. Keep it." }],
  cta: { text: "See how Beacon executes implementation work alongside your existing tools.", route: "demo_request" },
  last_verified: "2026-11-18",
};
const BODY = JSON.stringify(CMP);

describe("the real comparison draft in the Preview", () => {
  it("shows the summary table with the rival's name, without source tags, then the parts, the date and the call to action once", () => {
    render(<DraftTabs kind="comparison_page" value={BODY} onChange={() => undefined} canEdit={false} rival="PSA software" />);
    const page = screen.getByLabelText("Draft preview");
    const table = within(page).getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((head) => head.textContent)).toEqual(["Criterion", "Beacon", "PSA software"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table).toHaveTextContent("Configuration tasks completed about 85% faster with Beacon agents.");
    expect(page).not.toHaveTextContent("[S:");
    for (const heading of ["When to choose PSA software", "When to choose Beacon", "Using them together"]) expect(within(page).getByRole("heading", { name: heading })).toBeInTheDocument();
    expect(page).toHaveTextContent("Keep your project tool; Beacon does the implementation work it tracks.");
    expect(page).toHaveTextContent("Last verified: 18 Nov 2026");
    expect(page.textContent?.match(/See how Beacon executes implementation work alongside your existing tools\./g)).toHaveLength(1);
    expect(page).not.toHaveTextContent("asset_id");
    expect(screen.getByRole("link", { name: "how to manage configuration dependencies" })).toHaveAttribute("href", "https://www.beacon.li/blog/how-to-manage");
    expect(page).not.toHaveTextContent("{");
  });

  it("calls the third column Other when no rival is known, and the call to action object's route name is never a live link", () => {
    render(<DraftTabs kind="comparison_page" value={BODY} onChange={() => undefined} canEdit={false} />);
    const page = screen.getByLabelText("Draft preview");
    expect(within(page).getAllByRole("columnheader")[2]).toHaveTextContent("Other");
    expect(within(page).getByRole("heading", { name: "When to choose the other option" })).toBeInTheDocument();
    expect(within(page).queryByRole("link", { name: /See how Beacon executes/ })).toBeNull();
  });

  it("keeps every key when the draft is edited and saved: the table, the parts, the date and the call to action object", () => {
    const draft = parseDraft(BODY)!;
    const saved = JSON.parse(serializeDraft({ ...draft, h1: "Beacon vs PSA tools" }));
    expect(saved.h1).toBe("Beacon vs PSA tools");
    for (const key of ["summary_table", "when_to_choose_other", "when_to_choose_beacon", "use_together", "last_verified"]) expect(saved[key]).toEqual((CMP as Record<string, unknown>)[key]);
    expect(saved.cta).toEqual(CMP.cta);
  });
});

describe("other ways of writing the table and the parts", () => {
  it("reads rows as lists, as objects, as {columns, rows} and as words, and a source address adds a Source column", () => {
    expect(tableOf([["Criterion", "Beacon"], ["Role", "Does the work"]])).toEqual({ head: ["Criterion", "Beacon"], rows: [["Role", "Does the work"]] });
    expect(tableOf({ columns: ["A", "B"], rows: [["1", "2"]] })).toEqual({ head: ["A", "B"], rows: [["1", "2"]] });
    expect(tableOf([{ topic: "Role", beacon: "x" }])).toEqual({ head: ["Topic", "Beacon"], rows: [["Role", "x"]] });
    expect(tableOf("| A | B |\n| --- | --- |\n| 1 | 2 |")).toBe("| A | B |\n| --- | --- |\n| 1 | 2 |");
    const sourced = tableOf([{ criterion: "Role", beacon: "x", other: "y", source_url: "https://example.com/p" }], "Acme");
    expect(sourced).toEqual({ head: ["Criterion", "Beacon", "Acme", "Source"], rows: [["Role", "x", "y", "https://example.com/p"]] });
    expect(tableOf(7)).toBeNull();
    expect(tableOf([])).toBeNull();
  });

  it("reads a part as words, bullets or {items}, and a date as it is written when it is not an ISO date", () => {
    expect(bulletsOf(["Fast go-live", { title: "Capacity", body: "More done" }])).toBe("- Fast go-live\n- **Capacity:** More done");
    expect(bulletsOf({ items: ["One", "Two"] })).toBe("- One\n- Two");
    expect(bulletsOf(null)).toBe("");
    expect(dayOf("2026-11-18")).toBe("18 Nov 2026");
    expect(dayOf("last week")).toBe("last week");
  });
});
