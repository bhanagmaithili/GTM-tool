import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WorkflowChannelDetail, WorkflowSection } from "@/shared/api/generated/model";
import { sectionOf } from "../detail/SummarySection";
import { PreflightTable, chipOf, type PreflightRow } from "./PreflightTable";
import { SectionAiTracking } from "./SectionAiTracking";
import { SectionAudit } from "./SectionAudit";
import { TrackingSection, preflightOf } from "./TrackingSection";

afterEach(cleanup);
const people = [{ id: "u1", name: "Vinay Appalla" }, { id: "u2", name: "Raghav Kumar" }];
const o = (value: string, label = value, extra = {}) => ({ value, label, ...extra });
const f = (key: string, label: string, kind: string, extra = {}) => ({ key, label, kind, options: [], default: null, required: false, note: "", when_in: [], ...extra });
const aiFields = [
  f("prompts_watched", "Prompts watched", "text", { read_only: true, source: "BeaconTrack", note: "Read-only here." }),
  f("read_every", "Read every", "text", { read_only: true, source: "BeaconTrack", default: "Week" }),
  f("engines", "Engines", "multi", { options: [o("chatgpt", "ChatGPT"), o("claude", "Claude"), o("aio", "Google AI Overviews"), o("perplexity", "Perplexity", { disabled: true, reason: "Not in BeaconTrack today" }), o("gemini", "Gemini", { disabled: true, reason: "Not in BeaconTrack today" })], default: ["chatgpt", "claude", "aio"] }),
  f("competitors", "Competitors tracked", "text", { note: "Used to tell cited for a competitor and not for Beacon." }),
  f("gap_is", "A gap is", "dropdown", { options: [o("competitor_only", "Cited for a competitor and not for Beacon")], default: "competitor_only" }),
];
const auditFields = [
  f("property", "Search Console property", "text", { read_only: true, source: "Connections", note: "Change it in Connections, not here." }),
  f("run", "Run", "dropdown", { required: true, options: [o("weekly", "Weekly on Monday"), o("monthly", "Monthly")], default: "weekly" }),
  f("min_severity", "Show findings at least", "dropdown", { required: true, options: [o("low", "Low"), o("medium", "Medium"), o("high", "High")], default: "medium", note: "Low findings are kept but not turned into tasks." }),
  f("fix_owner", "Fix owner", "person", { required: true }),
];
const sec = (name: string, fields: object[]) => ({ name, fields, values: {}, editable: true, note: null }) as unknown as WorkflowSection;
const rows: PreflightRow[] = [{ key: "pages", input: "Pages (the list to audit)", source: "Site map and Search Console pages", state: "to_build" }, { key: "max", input: "Maximum links to check", source: "Fixed at 50 per run", state: "ready" }];

describe("AI-answers tracking section", () => {
  it("shows Prompts watched and Read every read only, ticks the engines BeaconTrack carries and greys the others with their reason", async () => {
    const onChange = vi.fn();
    render(<SectionAiTracking section={sec("AI-answers tracking", aiFields)} values={{ engines: ["chatgpt", "claude", "aio"], prompts_watched: "106 prompts, read 19 Nov" }} onChange={onChange} people={people} readOnly={false} />);
    const prompts = screen.getByLabelText("Prompts watched") as HTMLInputElement;
    expect(prompts.readOnly).toBe(true);
    expect(prompts.value).toBe("106 prompts, read 19 Nov");
    expect((screen.getByLabelText("Read every") as HTMLInputElement).value).toBe("Week"); // the field default
    const engines = within(screen.getByRole("group", { name: "Engines" }));
    for (const name of ["ChatGPT", "Claude", "Google AI Overviews"]) expect((engines.getByRole("checkbox", { name }) as HTMLInputElement).checked).toBe(true);
    for (const name of ["Perplexity", "Gemini"]) expect((engines.getByRole("checkbox", { name: new RegExp(name) }) as HTMLInputElement).disabled).toBe(true);
    expect(engines.getAllByText("Not in BeaconTrack today")).toHaveLength(2); // the reason sits next to each greyed engine
    await userEvent.click(engines.getByRole("checkbox", { name: "Claude" }));
    expect(onChange).toHaveBeenCalledWith("engines", ["chatgpt", "aio"]);
    await userEvent.click(engines.getByRole("checkbox", { name: /Gemini/ }));
    expect(onChange).toHaveBeenCalledTimes(1); // a greyed engine cannot be ticked
  });

  it("takes the competitors and the gap rule from the person, and shows nothing that is saved but not active", async () => {
    const onChange = vi.fn();
    render(<SectionAiTracking section={sec("AI-answers tracking", aiFields)} values={{}} onChange={onChange} people={people} readOnly={false} />);
    await userEvent.type(screen.getByLabelText("Competitors tracked"), "A");
    expect(onChange).toHaveBeenCalledWith("competitors", "A");
    expect((screen.getByLabelText("A gap is") as HTMLSelectElement).value).toBe("competitor_only");
    expect(document.body.textContent).not.toMatch(/Saved, not active yet/);
  });

  it("a field that applies only under a condition is shown only then", () => {
    const fields = [...aiFields, f("note_to", "Tell when a gap appears", "person", { when: "gap_is", when_in: ["either"] })];
    const { rerender } = render(<SectionAiTracking section={sec("AI-answers tracking", fields)} values={{ gap_is: "competitor_only" }} onChange={vi.fn()} people={people} readOnly={false} />);
    expect(screen.queryByLabelText("Tell when a gap appears")).toBeNull();
    rerender(<SectionAiTracking section={sec("AI-answers tracking", fields)} values={{ gap_is: "either" }} onChange={vi.fn()} people={people} readOnly={false} />);
    expect(screen.getByLabelText("Tell when a gap appears")).toBeTruthy();
  });
});

describe("Audit section and preflight", () => {
  it("has the Search Console property read only, Run with only Weekly on Monday and Monthly, the severity threshold and the fix owner, and none of the unbuilt options", async () => {
    const onChange = vi.fn();
    render(<SectionAudit section={sec("Audit", auditFields)} values={{ property: "sc-domain:beacon.li" }} onChange={onChange} people={people} readOnly={false} preflight={rows} />);
    const prop = screen.getByLabelText("Search Console property") as HTMLInputElement;
    expect(prop.readOnly).toBe(true);
    expect(prop.value).toBe("sc-domain:beacon.li");
    expect(screen.getByText("Change it in Connections, not here.")).toBeTruthy();
    expect(within(screen.getByLabelText("Run")).getAllByRole("option").map((x) => x.textContent)).toEqual(["Weekly on Monday", "Monthly"]);
    expect(within(screen.getByLabelText("Show findings at least")).getAllByRole("option").map((x) => x.textContent)).toEqual(["Low", "Medium", "High"]);
    await userEvent.selectOptions(screen.getByLabelText("Fix owner"), "u1");
    expect(onChange).toHaveBeenCalledWith("fix_owner", "u1");
    for (const gone of [/Fortnight/i, /Re-check after/i, /Daily/i, /Checks list/i, /Findings go to/i, /Saved, not active yet/]) expect(document.body.textContent).not.toMatch(gone);
  });

  it("a read-only value the source has not given shows Not connected, never a blank or a made-up number", () => {
    render(<SectionAiTracking section={sec("AI-answers tracking", aiFields)} values={{ prompts_watched: "" }} onChange={vi.fn()} people={people} readOnly={false} />);
    expect((screen.getByLabelText("Prompts watched") as HTMLInputElement).value).toBe("Not connected");
  });

  it("a preflight input that failed says Missing and is not shown as passing", () => {
    render(<PreflightTable title="Preflight" rows={[{ key: "a", input: "Answers", source: "BeaconTrack", state: "missing", detail: "No answers for this week" }, ...rows]} />);
    expect(within(screen.getByTestId("preflight")).getByText("Answers").closest("tr")).toHaveTextContent("Missing");
    expect(within(screen.getByTestId("preflight")).getByText("No answers for this week")).toBeTruthy();
  });

  it("lists each input the audit is sent, where the CRM gets it, and whether it is ready", () => {
    render(<PreflightTable title="Preflight: what the audit is sent" rows={rows} footnote="A dry run shows the exact list." />);
    const table = within(screen.getByTestId("preflight"));
    expect(table.getByText("Pages (the list to audit)").closest("tr")).toHaveTextContent("To build");
    expect(table.getByText("Maximum links to check").closest("tr")).toHaveTextContent("Ready");
    expect(table.getByText("A dry run shows the exact list.")).toBeTruthy();
  });

  it("shows no preflight table when the server sent no rows, and keeps the section read only for a read-only channel", () => {
    render(<SectionAudit section={sec("Audit", auditFields)} values={{ run: "weekly" }} onChange={vi.fn()} people={people} readOnly preflight={[]} />);
    expect(screen.queryByTestId("preflight")).toBeNull();
    expect((screen.getByLabelText("Run") as HTMLSelectElement).disabled).toBe(true);
  });

  it("the page's picker chooses by section name and the preflight rows are placed by the section they name", () => {
    render(<TrackingSection section={sec("Audit", auditFields)} values={{}} onChange={vi.fn()} people={people} readOnly={false} />);
    expect(screen.getByRole("region", { name: "Audit" })).toBeTruthy();
    cleanup();
    render(<TrackingSection section={sec("AI-answers tracking", aiFields)} values={{}} onChange={vi.fn()} people={people} readOnly={false} />);
    expect(screen.getByRole("region", { name: "AI-answers tracking" })).toBeTruthy();
    const data = { preflight: [{ ...rows[0], section: "Audit" }, { ...rows[1], section: "AI-answers tracking" }, { key: "x", input: "Both", source: "s", state: "ready" }] } as unknown as WorkflowChannelDetail;
    expect(preflightOf(data, "Audit").map((r) => r.key)).toEqual(["pages", "x"]);
    expect(preflightOf(data, "AI-answers tracking").map((r) => r.key)).toEqual(["max", "x"]);
  });

  it("the Summary links of the audit gaps open the Audit section", () => {
    expect(sectionOf("audit inputs")).toBe("Audit");
    expect(sectionOf("fix owner")).toBe("Audit");
    expect(sectionOf("Audit: Fix owner")).toBe("Audit"); // the server's "Section: Field" form
    expect(sectionOf("AI-answers tracking: Competitors tracked")).toBe("AI-answers tracking");
  });

  it("a row that says Not checked yet wears one neutral grey chip, never To build; To build, Missing and Ready keep their own", () => {
    const some: PreflightRow[] = [
      { key: "a", input: "Answers", source: "BeaconTrack", state: "to_build", detail: "Not checked yet: the run reads it at run time" },
      { key: "b", input: "Competitors", source: "This section", state: "missing", detail: "Add competitor names" },
      { key: "c", input: "Monitor builder", source: "CRM", state: "to_build", detail: "The dry run does not exist yet" },
      { key: "d", input: "Beacon domains", source: "Settings", state: "ready" },
    ];
    render(<PreflightTable title="Preflight" rows={some} />);
    const row = (name: string) => within(screen.getByTestId("preflight")).getByText(name).closest("tr") as HTMLElement;
    expect(row("Answers")).toHaveTextContent("Not checked");
    expect(row("Answers")).not.toHaveTextContent("To build");
    expect(row("Competitors")).toHaveTextContent("Missing");
    expect(row("Monitor builder")).toHaveTextContent("To build");
    expect(row("Beacon domains")).toHaveTextContent("Ready");
    expect(chipOf({ state: "missing", detail: "Not checked yet" })).toEqual({ label: "Not checked", color: "gray" });
    expect(chipOf({ state: "ready", detail: "Not checked yet" }).label).toBe("Ready"); // a passing row is never downgraded
  });
});
