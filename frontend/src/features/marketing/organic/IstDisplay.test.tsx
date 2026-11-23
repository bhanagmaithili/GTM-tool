import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { day, dayTime } from "./fmt";
import SiteAuditPage from "./SiteAuditPage";
import { finding, show, siteAudit, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());

describe("dates are the team's (IST), whatever the browser's zone", () => {
  it("a UTC time with no offset is read as UTC and shown in IST (the day can move)", () => {
    expect(day("2026-11-22T20:00:00")).toBe("23 Nov"); // 20:00 UTC = 01:30 IST next day
    expect(dayTime("2026-11-22T23:32:00")).toBe("23 Nov 05:02 IST"); // the zone is named
    expect(day("2026-11-22T20:00:00Z")).toBe("23 Nov");
  });
  it("a plain date stays that date", () => {
    expect(day("2026-11-19")).toBe("19 Nov");
  });
});

describe("Open Website fix on every row that has one", () => {
  it("a Fixed row and an Ignored row with a piece_url show Open Website fix; one without does not", async () => {
    stubApi(siteAudit({ findings: [
      finding({ id: "a", page: "/fixed", status: "fixed", flag: null, piece_url: "/marketing/pieces/p1" }),
      finding({ id: "b", page: "/ignored", status: "dismissed", piece_url: "/marketing/pieces/p2" }),
      finding({ id: "c", page: "/none", status: "dismissed" }),
    ] }));
    show(<SiteAuditPage />);
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(await screen.findByLabelText(/Status/), { target: { value: "" } });
    const links = screen.getAllByRole("link", { name: "Open Website fix" });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/marketing/pieces/p1", "/marketing/pieces/p2"]);
  });
});


describe("the Next run time and the Runs tables are in IST", () => {
  it("a naive UTC next_run (00:30) reads 06:00 IST", async () => {
    stubApi(siteAudit({ next_run: "2026-11-24T00:30:00" }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("Next run, 06:00 IST")).toBeTruthy();
  });
  it("a run time with no zone from the server shows in IST with IST", async () => {
    stubApi(siteAudit({ runs: [{ id: "1", at: "2026-11-22T23:32:00", what: "Site audit", status: "done", message: "Done.", what_to_do: "Nothing." }] }));
    show(<SiteAuditPage />);
    expect(await screen.findByText("23 Nov 05:02 IST")).toBeTruthy();
  });
});

describe("under 640px the findings and gaps become stacked cards (the buttons stay on screen)", () => {
  it("the table, header and rows switch display at the sm breakpoint; every cell carries its column name", async () => {
    stubApi(siteAudit({ findings: [finding()] }));
    show(<SiteAuditPage />);
    const table = (await screen.findByText("/pricing")).closest("table")!;
    expect(table.className).toContain("block");
    expect(table.className).toContain("sm:table");
    expect(table.className.split(" ")).not.toContain("min-w-[44rem]"); // only from sm up (sm:min-w-...)
    expect(table.querySelector("thead")!.className).toContain("hidden");
    expect(table.querySelector("tbody tr")!.className).toContain("sm:table-row");
    expect([...table.querySelectorAll("tbody td")].map((td) => td.getAttribute("data-label"))).toEqual(["Severity", "Page", "What is wrong", "First seen", "Status", ""]);
    expect(screen.getByRole("button", { name: "Add to Plan" })).toBeTruthy(); // the same buttons, one set of rows
  });
});
