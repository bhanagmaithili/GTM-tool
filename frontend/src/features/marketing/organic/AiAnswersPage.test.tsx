import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AiAnswersPage from "./AiAnswersPage";
import { aiAnswers, show, stubApi } from "./testKit";
import { NEVER_RAN, NOT_CITED_4_WEEKS, NOT_ON_NEW_FLOW, NOT_TRACKED_YET, NO_COMPETITORS } from "./words";

afterEach(() => vi.restoreAllMocks());
const gap = { id: "g1", prompt: "How do I speed up enterprise SaaS implementations?", engine: "Google AI Overviews", cited_instead: ["Competitor A", "Competitor B"], seen_weeks: 3, status: "open" as const };
const BANNERS = {
  "BeaconTrack is not connected": "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent.",
  "BeaconTrack has no answers for the week": "Monitor not run: BeaconTrack returned no answers for the week of 15 Nov. Nothing was spent.",
  "no competitors are set": NO_COMPETITORS,
} as const;

describe("AI answers page: every state of screen 6 on this screen, in the exact words", () => {
  it("never run: says so and what to press", async () => {
    stubApi(aiAnswers({ last_read_at: null, prompts_tracked: null, citations: { chatgpt: null, claude: null, google_aio: null }, mention_rate: null, trend: [] }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(NEVER_RAN)).toBeTruthy();
    expect(NEVER_RAN).toBe('The monitor has not run yet. It runs on Monday at 06:00, or press "Run the monitor now".');
    expect(screen.getAllByText("Not read yet").length).toBeGreaterThan(0); // no invented zeros
  });

  it.each(Object.entries(BANNERS))("a refusal banner from the API is shown as sent: %s", async (_name, text) => {
    stubApi(aiAnswers({ banner: { kind: text === NO_COMPETITORS ? "warn" : "bad", text } }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(text)).toBeTruthy();
  });

  it("the agent says an input is missing: the run row shows the words and that no paid run was made", async () => {
    const message = "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made.";
    stubApi(aiAnswers({ runs: [{ id: "r1", at: "2026-11-17T10:44:00Z", status: "needs_input", message, what_to_do: "Reqs and the builder look at the preflight; the person does nothing." }] }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(message)).toBeTruthy();
    expect(screen.getByText("Reqs and the builder look at the preflight; the person does nothing.")).toBeTruthy();
  });

  it("Run the monitor now: a refusal (409) is shown on this screen in the API's words", async () => {
    const calls = stubApi(aiAnswers(), BANNERS["BeaconTrack is not connected"]);
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Run the monitor now" }));
    expect(await screen.findByText(BANNERS["BeaconTrack is not connected"])).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.url)).toEqual(["/api/v2/marketing/organic/ai-answers/run"]);
  });

  it("Add to Plan while the channel is not on the new flow: the exact words, nothing created", async () => {
    stubApi(aiAnswers({ gaps: [gap] }), NOT_ON_NEW_FLOW);
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Plan" }));
    expect(await screen.findByText(NOT_ON_NEW_FLOW)).toBeTruthy();
    expect(NOT_ON_NEW_FLOW).toBe("Not added: this channel is not on the new flow yet. Raghav approves the setup, then the CEO switches it on.");
  });

  it("the gap is already in Plan: the words and an Open slot link", async () => {
    stubApi(aiAnswers({ gaps: [gap] }), "Already in Plan: slot 12 Dec.");
    show(<AiAnswersPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Plan" }));
    expect(await screen.findByText(/Already in Plan: slot 12 Dec\./)).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Open slot" }).length).toBeGreaterThan(0);
  });

  it("gaps: filter by status, Ignore and Reopen are buttons a person presses (nothing is sent before)", async () => {
    const calls = stubApi(aiAnswers({ gaps: [gap, { ...gap, id: "g2", prompt: "Best way to cut implementation time", status: "ignored", ignored_by: "Vinay" }] }));
    show(<AiAnswersPage />);
    await screen.findByText(gap.prompt);
    expect(screen.queryByText("Best way to cut implementation time")).toBeNull(); // Open is the default filter
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
    fireEvent.change(screen.getByLabelText(/Status/), { target: { value: "ignored" } });
    expect(screen.getByText("Ignored by Vinay")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/gaps/g2/reopen"))).toBe(true));
  });

  it("a page linked to a gap and still not cited after 4 weeks says so; an old-flow page says not tracked", async () => {
    const old = new Date(Date.now() - 40 * 86400_000).toISOString();
    stubApi(aiAnswers({ published: [{ piece_id: "p1", title: "A linked page", published_on: old, gap_id: "g1" }, { piece_id: "p2", title: "An old-flow page", published_on: old, gap_id: null }] }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(NOT_CITED_4_WEEKS)).toBeTruthy();
    expect(screen.getByText("Not tracked yet")).toBeTruthy();
    expect(screen.getByText("Not linked to a gap")).toBeTruthy();
  });

  it("tracked=false on a page linked to a gap says the live address is missing, in the exact words", async () => {
    stubApi(aiAnswers({ published: [{ piece_id: "p1", title: "Linked, no address", published_on: new Date().toISOString(), gap_id: "g1", tracked: false }] }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(NOT_TRACKED_YET)).toBeTruthy();
    expect(NOT_TRACKED_YET).toBe("Not tracked yet: the live address of this page is missing, so citations cannot be matched. Enter it in Publish.");
  });

  it("next read is a date from the API and is shown as its weekday", async () => {
    stubApi(aiAnswers({ next_read: "2026-11-23" }));
    show(<AiAnswersPage />);
    expect(await screen.findByText(/next read Monday/)).toBeTruthy();
  });

  it("the header and numbers come from the API; nothing is hard-coded", async () => {
    stubApi(aiAnswers({ prompts_tracked: 7, citations: { chatgpt: 1, claude: 2, google_aio: 3 }, mention_rate: 50 }));
    show(<AiAnswersPage />);
    expect(await screen.findByText("50%")).toBeTruthy();
    expect(screen.getByText("Prompts tracked").previousSibling?.textContent).toBe("7");
    expect(screen.queryByText(/106|39\.3/)).toBeNull();
  });

  it("the trend draws only real weeks (a week an engine was not read is a gap, not a zero)", async () => {
    stubApi(aiAnswers());
    show(<AiAnswersPage />);
    expect(await screen.findByRole("img", { name: "Weekly citations per engine" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Weekly citations per engine" }).querySelectorAll("circle").length).toBe(5); // 2 + 2 + 1 points; the missing Google week has none
  });
});

describe("deep links from the API", () => {
  it("Open slot goes to the slot_url the API gives", async () => {
    stubApi(aiAnswers({ gaps: [{ ...gap, status: "in_plan", slot_date: "2026-12-12", slot_url: "/marketing/content/plan?slot=s1" }] }));
    fireEvent.change(await (async () => { show(<AiAnswersPage />); return screen.findByLabelText(/Status/); })(), { target: { value: "in_plan" } });
    expect(screen.getByRole("link", { name: "Open slot" }).getAttribute("href")).toBe("/marketing/content/plan?slot=s1");
  });
});
