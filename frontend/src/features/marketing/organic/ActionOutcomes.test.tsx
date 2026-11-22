import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AiAnswersPage from "./AiAnswersPage";
import SiteAuditPage from "./SiteAuditPage";
import { aiAnswers, finding, show, siteAudit, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());
const gap = { id: "g1", prompt: "How do I speed up implementations?", engine: "ChatGPT", cited_instead: ["A"], seen_weeks: 2, status: "open" as const };
const FORBIDDEN = "Only a marketing admin can do that.";

describe("every button says what happened: success in short words, failure in the API's exact words", () => {
  it("Gap: Add to Plan says where (with a link to the slot)", async () => {
    stubApi(aiAnswers({ gaps: [gap] }), undefined, undefined, undefined, { slot_id: "s1", slot_date: "2026-12-12" });
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Plan" }));
    expect(await screen.findByText(/Added to Plan: slot 12 Dec\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open slot" }).getAttribute("href")).toBe("/marketing/content/plan?slot=s1");
  });
  it("Gap: Ignore says Ignored", async () => {
    stubApi(aiAnswers({ gaps: [gap] }));
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Ignore" }));
    expect(await screen.findByText("Ignored. It stays quiet until you reopen it.")).toBeTruthy();
  });
  it("Gap: Reopen says Reopened", async () => {
    stubApi(aiAnswers({ gaps: [{ ...gap, status: "ignored" }] }));
    show(<AiAnswersPage />);
    fireEvent.change(await screen.findByLabelText(/Status/), { target: { value: "ignored" } });
    fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
    expect(await screen.findByText("Reopened. It is open again.")).toBeTruthy();
  });
  it("Gap: a refusal (403) shows the API's exact text, never nothing", async () => {
    stubApi(aiAnswers({ gaps: [gap] }), FORBIDDEN);
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Ignore" }));
    expect(await screen.findByText(FORBIDDEN)).toBeTruthy();
  });
  it("Run the monitor now: Started, and a refusal shows its words", async () => {
    stubApi(aiAnswers());
    const { unmount } = show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Run the monitor now" }));
    expect(await screen.findByText(/^Started\. It shows under Runs when it finishes\./)).toBeTruthy();
    unmount();
    vi.restoreAllMocks();
    stubApi(aiAnswers(), FORBIDDEN);
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Run the monitor now" }));
    expect(await screen.findByText(FORBIDDEN)).toBeTruthy();
  });

  it.each([
    ["Fix it (make a task)", { task_url: "/marketing/my-day?task=t1" }, /^Task made for the fix owner\./, "Open task"],
    ["Add to Plan", { piece_id: "p9", piece_url: "/marketing/pieces/p9", already: false, message: "x" }, /^Website fix made: it is a draft piece in Pieces\. Nothing was published or sent\./, "Open Website fix"],
    ["Ignore", {}, /^Ignored\. It stays quiet unless the problem changes\./, null],
  ])("Finding: %s says what it did", async (button, body, words, link) => {
    stubApi(siteAudit({ findings: [finding()] }), undefined, undefined, undefined, body);
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: button }));
    expect(await screen.findByText(words)).toBeTruthy();
    if (link) expect(screen.getAllByRole("link", { name: link }).length).toBeGreaterThan(0);
  });
  it.each([["Confirm fixed", "Confirmed fixed. Thank you."], ["It is still wrong", "Marked still wrong. It is open again and its task was reopened."]])("Finding: %s says what it did", async (button, words) => {
    stubApi(siteAudit({ findings: [finding({ status: "fixed", flag: "please_check" })] }));
    show(<SiteAuditPage />);
    fireEvent.change(await screen.findByLabelText(/Status/), { target: { value: "check" } });
    fireEvent.click(screen.getByRole("button", { name: button }));
    expect(await screen.findByText(words)).toBeTruthy();
  });
  it("Finding: asking again says Already made, and a finding with a Website fix shows Open Website fix instead of Add to Plan", async () => {
    stubApi(siteAudit({ findings: [finding()] }), undefined, undefined, undefined, { piece_id: "p9", piece_url: "/marketing/pieces/p9", already: true, message: "x" });
    const { unmount } = show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Plan" }));
    expect(await screen.findByText("Already made: this finding has a Website fix. Open it from the row.")).toBeTruthy();
    unmount();
    vi.restoreAllMocks();
    stubApi(siteAudit({ findings: [finding({ piece_id: "p9", piece_url: "/marketing/pieces/p9" })] }));
    show(<SiteAuditPage />);
    expect((await screen.findByRole("link", { name: "Open Website fix" })).getAttribute("href")).toBe("/marketing/pieces/p9");
    expect(screen.queryByRole("button", { name: "Add to Plan" })).toBeNull();
  });
  it("Finding: a refusal (403) shows the API's exact text", async () => {
    stubApi(siteAudit({ findings: [finding()] }), FORBIDDEN);
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Ignore" }));
    expect(await screen.findByText(FORBIDDEN)).toBeTruthy();
  });
  it("Run the audit now: Started", async () => {
    stubApi(siteAudit());
    show(<SiteAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Run the audit now" }));
    expect(await screen.findByText(/^Started\. It shows under Runs when it finishes\./)).toBeTruthy();
  });
  it("a Partial run shows Partial, its summary and the hint to re-run with fewer pages", async () => {
    stubApi(siteAudit({ runs: [{ id: "1", at: "2026-11-23T01:00:00Z", what: "Site audit", status: "partial", message: "Checked 40 of 118 pages before it stopped.", what_to_do: "Run again." }] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("Partial")).toBeTruthy();
    expect(screen.getByText("Checked 40 of 118 pages before it stopped.")).toBeTruthy();
    expect(screen.getByText("Re-run with fewer pages.")).toBeTruthy();
  });
});
