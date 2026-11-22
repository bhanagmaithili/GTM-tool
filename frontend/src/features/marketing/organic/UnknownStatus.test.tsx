import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AiAnswersPage from "./AiAnswersPage";
import SiteAuditPage from "./SiteAuditPage";
import { aiAnswers, finding, show, siteAudit, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());
const runs = [
  { id: "1", at: "2026-11-23T01:00:00Z", what: "Site audit", status: "partial", message: "Partial: 40 of 118 pages were checked.", what_to_do: "Run again." },
  { id: "2", at: "2026-11-23T02:00:00Z", what: "Site audit", status: "something_new", message: "A run in a state this screen has never seen.", what_to_do: "Nothing." },
] as never;

describe("a run status the screen does not know never crashes the page", () => {
  it("Site audit: Partial shows Partial with its summary and the hint; an unknown status shows as given", async () => {
    stubApi(siteAudit({ runs }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("Partial")).toBeTruthy();
    expect(screen.getByText("Partial: 40 of 118 pages were checked.")).toBeTruthy();
    expect(screen.getByText("Re-run with fewer pages.")).toBeTruthy();
    expect(screen.getByText("something_new")).toBeTruthy();
    expect(screen.getByText("A run in a state this screen has never seen.")).toBeTruthy();
  });
  it("AI answers: the same table, the same two rows", async () => {
    stubApi(aiAnswers({ runs }));
    show(<AiAnswersPage />);
    expect(await screen.findByText("Partial")).toBeTruthy();
    expect(screen.getByText("something_new")).toBeTruthy();
    expect(screen.getByText("A run in a state this screen has never seen.")).toBeTruthy();
  });
  it("findings and gaps with a value the screen does not know still render their rows", async () => {
    stubApi(siteAudit({ findings: [finding({ severity: "critical" as never, page: "/odd-finding" })] }));
    const { unmount } = show(<SiteAuditPage />);
    expect(await screen.findByText("/odd-finding")).toBeTruthy();
    unmount();
    vi.restoreAllMocks();
    stubApi(aiAnswers({ gaps: [{ id: "g", prompt: "An odd gap", engine: "X", cited_instead: [], seen_weeks: 1, status: "queued" as never }] }));
    show(<AiAnswersPage />);
    fireEvent.change(await screen.findByLabelText(/Status/), { target: { value: "" } }); // the default Open filter hides a status that is not open; All shows it, as given
    expect(await screen.findByText("An odd gap")).toBeTruthy();
    expect(screen.getByText("queued")).toBeTruthy();
  });
});


describe("a finding with no page (the API allows null)", () => {
  it("renders its row, says there is no page, and searching does not throw", async () => {
    const { fireEvent } = await import("@testing-library/react");
    stubApi(siteAudit({ findings: [finding({ page: null as never, detail: "A site-wide problem" })] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("A site-wide problem")).toBeTruthy();
    expect(screen.getByText("No page named")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search pages"), { target: { value: "pricing" } });
    expect(screen.queryByText("A site-wide problem")).toBeNull(); // filtered out, no crash
  });
});
