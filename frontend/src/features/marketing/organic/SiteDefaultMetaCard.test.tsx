import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import SiteAuditPage from "./SiteAuditPage";
import { NOT_SET } from "./SiteDefaultMetaCard";
import { show, siteAudit, stubApi } from "./testKit";

afterEach(() => vi.restoreAllMocks());
const box = async () => (await screen.findByLabelText("Site default meta description text")) as HTMLTextAreaElement;

describe("Site default meta description card (marketing admins only)", () => {
  it("a non-admin (the route answers 403) does not see it", async () => {
    stubApi(siteAudit());
    show(<SiteAuditPage />);
    await screen.findByText("Findings");
    await waitFor(() => expect(screen.queryByLabelText("Site default meta description text")).toBeNull());
    expect(screen.queryByText("Site default meta description")).toBeNull();
  });

  it("an admin sees the saved text, edits it, and Save PUTs only that text", async () => {
    const calls = stubApi(siteAudit(), undefined, { text: "Beacon automates enterprise implementations." });
    show(<SiteAuditPage />);
    const area = await box();
    expect(area.value).toBe("Beacon automates enterprise implementations.");
    expect(screen.getByText("44 / 500")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true); // nothing changed yet
    fireEvent.change(area, { target: { value: "A new fallback description." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved.")).toBeTruthy();
    const put = calls.filter((c) => c.method === "PUT");
    expect(put.map((c) => [c.url, JSON.parse(c.body!)])).toEqual([["/api/v2/marketing/control/audits/site-default-meta", { text: "A new fallback description." }]]);
  });

  it("not set: says so in the exact refusal words; the textarea stops at 500 characters", async () => {
    stubApi(siteAudit(), undefined, { text: "" });
    show(<SiteAuditPage />);
    const area = await box();
    expect(screen.getByText(NOT_SET)).toBeTruthy();
    expect(NOT_SET).toContain("Needs input: the site default meta description was not provided. The preflight shows what was sent. No paid run was made.");
    expect(area.maxLength).toBe(500);
    expect(screen.getByText("0 / 500")).toBeTruthy();
  });

  it("an empty save clears it", async () => {
    const calls = stubApi(siteAudit(), undefined, { text: "Old text." });
    show(<SiteAuditPage />);
    fireEvent.change(await box(), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Cleared. The audit will not run until a text is saved.")).toBeTruthy();
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ text: "" });
  });

  it("a failure shows the API's own error text and keeps what was typed", async () => {
    stubApi(siteAudit(), undefined, { text: "Old text." }, "Only a marketing admin can save this.");
    show(<SiteAuditPage />);
    const area = await box();
    fireEvent.change(area, { target: { value: "Typed text" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Only a marketing admin can save this.")).toBeTruthy();
    expect(area.value).toBe("Typed text");
  });
});
