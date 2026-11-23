import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { day, dayTime } from "./fmt";
import SiteAuditPage from "./SiteAuditPage";
import { finding, show, siteAudit, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());

describe("dates are the team's (IST), whatever the browser's zone", () => {
  it("a UTC time with no offset is read as UTC and shown in IST (the day can move)", () => {
    expect(day("2026-11-22T20:00:00")).toBe("23 Nov"); // 20:00 UTC = 01:30 IST next day
    expect(dayTime("2026-11-22T23:32:00")).toBe("23 Nov 05:02");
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
