import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import SiteAuditPage from "./SiteAuditPage";
import { finding, show, siteAudit, stubApi } from "./testKit";
import { AUDITS_OFF, NOT_ON_NEW_FLOW_FINDING, NO_FIX_OWNER, noFindings } from "./words";

afterEach(() => vi.restoreAllMocks());

describe("Site audit page: every state of screen 6 on this screen, in the exact words", () => {
  it.each([
    ["audits are switched off", AUDITS_OFF],
    ["the site map has no pages", "Audit not run: the site map has no pages. Nothing was sent to Studio and nothing was spent."],
    ["Search Console is not connected", "Audit ran without Search Console: pages are not ordered by weight. Connect it in Connections."],
  ])("banner from the API, as sent: %s", async (_name, text) => {
    stubApi(siteAudit({ banner: { kind: "bad", text } }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(text)).toBeTruthy();
  });

  it("Run the audit now: audits off is refused with the exact words on this screen", async () => {
    const calls = stubApi(siteAudit(), AUDITS_OFF);
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Run the audit now" }));
    expect(await screen.findByText(AUDITS_OFF)).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.url)).toEqual(["/api/v2/marketing/organic/site-audit/run"]);
  });

  it("runs: input not provided and no answer in time are shown in the API's words with what to do", async () => {
    const needs = "Needs input: naming rules were not provided. The preflight shows what was sent. No paid run was made.";
    const late = "The audit did not finish: no answer from Studio after 30 minutes. It will try again on the next run.";
    stubApi(siteAudit({ runs: [{ id: "1", at: "2026-11-18T04:49:00Z", what: "Site audit, full", status: "needs_input", message: needs, what_to_do: "Builder fixes; the person does nothing." }, { id: "2", at: "2026-11-19T00:26:00Z", what: "Site audit, full", status: "failed", message: late, what_to_do: "Run now, or wait." }] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(needs)).toBeTruthy();
    expect(screen.getByText(late)).toBeTruthy();
    expect(screen.getByText("Builder fixes; the person does nothing.")).toBeTruthy();
  });

  it("the run finds nothing: No findings, with the pages checked and the date", async () => {
    stubApi(siteAudit({ runs: [{ id: "1", at: "2026-11-24T00:30:00Z", what: "Site audit", status: "done", message: "", what_to_do: "" }] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(noFindings(118, "24 Nov"))).toBeTruthy();
    expect(noFindings(118, "24 Nov")).toBe("No findings: 118 pages checked on 24 Nov, nothing wrong.");
  });

  it("findings below the chosen severity are hidden, said in words, and Show them shows them", async () => {
    stubApi(siteAudit({ hidden_count: 2, threshold: "medium", findings: [finding({ id: "a", severity: "medium", page: "/visible" }), finding({ id: "b", severity: "low", page: "/hidden-one", hidden_below_threshold: true })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(/2 low findings are hidden by "Show findings at least: Medium"\./)).toBeTruthy();
    expect(screen.queryByText("/hidden-one")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show them" }));
    expect(screen.getByText("/hidden-one")).toBeTruthy(); // Show them also lowers the severity filter, or the filter would hide them again
  });

  it("with no threshold from the API, hidden Medium findings are worded as High; Fixed with no date still says please check", async () => {
    stubApi(siteAudit({ hidden_count: 1, findings: [finding({ id: "m", severity: "medium", hidden_below_threshold: true }), finding({ id: "x", status: "fixed", flag: "please_check" })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(/1 medium finding is hidden by "Show findings at least: High"\./)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Status/), { target: { value: "fixed" } });
    expect(await screen.findByText("Fixed: please check.")).toBeTruthy();
  });

  it("Add to Plan while the channel is not on the new flow: the exact words (use Fix it meanwhile)", async () => {
    stubApi(siteAudit({ findings: [finding()] }), NOT_ON_NEW_FLOW_FINDING);
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Plan" }));
    expect(await screen.findByText(NOT_ON_NEW_FLOW_FINDING)).toBeTruthy();
    expect(NOT_ON_NEW_FLOW_FINDING).toBe('Not added: this channel is not on the new flow yet. Use "Fix it (make a task)" meanwhile.');
  });

  it("Fix it with no fix owner: the exact words, no task made", async () => {
    stubApi(siteAudit({ findings: [finding()] }), NO_FIX_OWNER);
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Fix it (make a task)" }));
    expect(await screen.findByText(NO_FIX_OWNER)).toBeTruthy();
    expect(NO_FIX_OWNER).toBe("No task made: the channel has no fix owner. Set one under Audit in the channel setup.");
  });

  it("a problem gone on the next run: Fixed, please check, with Confirm fixed and It is still wrong", async () => {
    const calls = stubApi(siteAudit({ findings: [finding({ status: "fixed", flag: "please_check", fixed_on: "2026-12-01T00:00:00Z" })] }));
    show(<SiteAuditPage />);
    fireEvent.change(await screen.findByLabelText(/Status/), { target: { value: "fixed" } });
    expect(await screen.findByText("Fixed on 1 Dec: please check.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "It is still wrong" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/findings/f1/still-wrong"))).toBe(true));
    expect(screen.getByRole("button", { name: "Confirm fixed" })).toBeTruthy();
  });

  it("still there after its task was closed: the API's note is shown under the finding", async () => {
    const note = "Still there on 1 Dec, although the task was closed on 28 Nov. The task was reopened for Vinay.";
    stubApi(siteAudit({ findings: [finding({ note, task_id: "t1", task_due: "2026-12-08T00:00:00Z" })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText(note)).toBeTruthy();
    expect(screen.getByText("task due 8 Dec")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open task" }).getAttribute("href")).toBe("/marketing/my-day");
    expect(screen.queryByRole("button", { name: "Fix it (make a task)" })).toBeNull(); // one task already
  });

  it("nothing is sent before a person presses a button, and the numbers come from the API", async () => {
    const calls = stubApi(siteAudit({ stats: { open: 4, high: 1, medium: 3, low: 0, pages_checked: 77, fixed_since: 2 }, findings: [finding()] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("1 / 3 / 0")).toBeTruthy();
    expect(screen.getByText("77")).toBeTruthy();
    expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
  });

  it("Search Console: not connected is said in words; connected shows only real values", async () => {
    stubApi(siteAudit({ search_console: { property: null, last_read: null, weeks_stored: null, unmatched_pages: null } }));
    const { unmount } = show(<SiteAuditPage />);
    expect(await screen.findByText(/Search Console is not connected, so pages are not ordered by weight/)).toBeTruthy();
    unmount();
    vi.restoreAllMocks();
    stubApi(siteAudit());
    show(<SiteAuditPage />);
    expect(await screen.findByText("12 weeks stored")).toBeTruthy();
    expect(screen.getByText("20 unmatched pages")).toBeTruthy();

  });
});

describe("deep links from the API", () => {
  it("Open task goes to the task_url the API gives", async () => {
    stubApi(siteAudit({ findings: [finding({ task_id: "t9", task_url: "/marketing/my-day?tab=my_day&task=t9" })] }));
    show(<SiteAuditPage />);
    expect((await screen.findByRole("link", { name: "Open task" })).getAttribute("href")).toBe("/marketing/my-day?tab=my_day&task=t9");
  });
});


describe("unmatched pages", () => {
  it("a 0 is not shown: there is no source for it yet, and a zero would be a claim the CRM cannot make", async () => {
    stubApi(siteAudit({ search_console: { property: "sc-domain:beacon.li", last_read: null, weeks_stored: 12, unmatched_pages: 0 } }));
    show(<SiteAuditPage />);
    await screen.findByText("12 weeks stored");
    expect(screen.queryByText(/unmatched pages/)).toBeNull();
  });
});


describe("the severity filter follows the channel's threshold", () => {
  it("starts at Medium and above when the threshold is Medium, at High when it is High, and a person can change it", async () => {
    stubApi(siteAudit({ threshold: "medium", findings: [finding({ id: "h", severity: "high", page: "/h" }), finding({ id: "m", severity: "medium", page: "/m" }), finding({ id: "l", severity: "low", page: "/l" })] }));
    show(<SiteAuditPage />);
    const select = (await screen.findByLabelText(/Severity/)) as HTMLSelectElement;
    expect(select.selectedOptions[0].textContent).toBe("Medium and above");
    expect(screen.getByText("/m")).toBeTruthy();
    expect(screen.queryByText("/l")).toBeNull();
    fireEvent.change(select, { target: { value: "high" } });
    expect(screen.queryByText("/m")).toBeNull();
    fireEvent.change(select, { target: { value: "low" } });
    expect(screen.getByText("/l")).toBeTruthy();
  });
});


describe("the Status filter says exactly what it names", () => {
  const rows = [
    finding({ id: "o1", page: "/open-1" }), finding({ id: "o2", page: "/open-2" }),
    ...["f1", "f2", "f3"].map((id) => finding({ id, page: `/fixed-${id}`, status: "fixed", flag: "please_check", fixed_on: "2026-11-19T00:00:00Z" })), finding({ id: "f4", page: "/fixed-f4", status: "fixed", flag: null }),
  ];
  it("Open lists only the 2 open rows (the stat says Open 2), Fixed the 4 fixed, Please check the 3 flagged, All all 6", async () => {
    stubApi(siteAudit({ stats: { open: 2, high: 2, medium: 0, low: 0, pages_checked: 118, fixed_since: 4 }, findings: rows }));
    show(<SiteAuditPage />);
    const status = (await screen.findByLabelText(/Status/)) as HTMLSelectElement;
    expect(status.selectedOptions[0].textContent).toBe("Open");
    expect(screen.getAllByText(/^\/(open|fixed)-/).map((n) => n.textContent)).toEqual(["/open-1", "/open-2"]);
    expect(screen.queryByText("Fixed on 19 Nov: please check.")).toBeNull();
    fireEvent.change(status, { target: { value: "fixed" } });
    expect(screen.getAllByText(/^\/(open|fixed)-/)).toHaveLength(4);
    fireEvent.change(status, { target: { value: "check" } });
    expect(screen.getAllByText(/^\/(open|fixed)-/).map((n) => n.textContent)).toEqual(["/fixed-f1", "/fixed-f2", "/fixed-f3"]);
    expect(screen.getAllByText("Fixed on 19 Nov: please check.")).toHaveLength(3);
    fireEvent.change(status, { target: { value: "" } });
    expect(screen.getAllByText(/^\/(open|fixed)-/)).toHaveLength(6);
  });

  it("Search Console shows the last stored week when the API gives it", async () => {
    stubApi(siteAudit({ search_console: { property: "sc-domain:beacon.li", last_read: null, weeks_stored: 12, last_week: "2026-11-15", unmatched_pages: null } }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("12 weeks stored, to 15 Nov")).toBeTruthy();
  });
});


describe("severity filter High with nothing left to show", () => {
  it("says how many findings are below High and hidden", async () => {
    stubApi(siteAudit({ threshold: "high", findings: [finding({ id: "m1", severity: "medium", page: "/m1" }), finding({ id: "m2", severity: "medium", page: "/m2" }), finding({ id: "l1", severity: "low", page: "/l1" })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("3 findings are below High and hidden.")).toBeTruthy();
  });
  it("one finding reads in the singular", async () => {
    stubApi(siteAudit({ threshold: "high", findings: [finding({ id: "m1", severity: "medium" })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("1 finding is below High and hidden.")).toBeTruthy();
  });
});
