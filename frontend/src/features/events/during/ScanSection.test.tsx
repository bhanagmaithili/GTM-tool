import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ScanSection } from "./ScanSection";
import { leadFrom } from "./scanLead";

const h = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./api", () => ({ useCapture: () => ({ mutate: h.mutate, isPending: false }) }));

const URL_ = "https://scan.example.app/";
const message = (data: unknown, origin = "https://scan.example.app", source?: Window | null) => act(() => { window.dispatchEvent(new MessageEvent("message", { data, origin, source })); });
const lead = (more: Record<string, unknown> = {}) => ({ source: "zippy-scan", type: "lead-saved", lead: { name: "Ada Lovelace", title: "VP Operations", company: "Acme", email: "ada@acme.com", priority: "P1", note: "Scanned badge.", ...more } });

describe("leadFrom", () => {
  it("maps a scanned lead: priority to rating, source scan, empty fields to null", () => {
    expect(leadFrom(lead())).toEqual({ name: "Ada Lovelace", title: "VP Operations", company: "Acme", email: "ada@acme.com", note: "Scanned badge.", rating: "hot", source: "scan" });
    expect(leadFrom(lead({ priority: "P3", email: "", company: "" }))).toMatchObject({ rating: "cold", email: null, company: null });
    expect(leadFrom(lead({ priority: "??" }))).toMatchObject({ rating: "warm" });
  });
  it("refuses anything that is not a lead from the scanner, and a lead with no name", () => {
    expect(leadFrom(null)).toBeNull();
    expect(leadFrom({ type: "lead-saved", lead: { name: "x" } })).toBeNull();
    expect(leadFrom(lead({ name: "  " }))).toBeNull();
    expect(leadFrom({ source: "zippy-scan", type: "something-else", lead: { name: "x" } })).toBeNull();
  });
  it("cuts fields to what the CRM accepts", () => {
    expect(leadFrom(lead({ name: "n".repeat(500) }))?.name).toHaveLength(240);
  });
});

describe("ScanSection", () => {
  beforeEach(() => h.mutate.mockReset());
  it("shows nothing while the scanner has no address", () => {
    const { container } = render(<ScanSection eventId="e1" eventName="CCO Summit London" url="" />);
    expect(container.textContent).toBe("");
  });
  it("saves a lead sent by the scanner's own frame, as an event lead from a scan", () => {
    render(<ScanSection eventId="e1" eventName="CCO Summit London" url={URL_} />);
    const frame = screen.getByTitle("Badge scanner") as HTMLIFrameElement;
    message(lead(), "https://scan.example.app", frame.contentWindow);
    expect(h.mutate).toHaveBeenCalledTimes(1);
    expect(h.mutate.mock.calls[0][0]).toMatchObject({ name: "Ada Lovelace", company: "Acme", rating: "hot", source: "scan" });
  });
  it("works with the CRM's own page: a lead from the same address saves, one from elsewhere does not", () => {
    render(<ScanSection eventId="e1" eventName="CCO Summit London" url="/booth-scan/index.html" />);
    const frame = screen.getByTitle("Badge scanner") as HTMLIFrameElement;
    expect(frame.getAttribute("src")).toBe("/booth-scan/index.html");
    message(lead(), "https://evil.example", frame.contentWindow);
    expect(h.mutate).not.toHaveBeenCalled();
    message(lead(), window.location.origin, frame.contentWindow);
    expect(h.mutate).toHaveBeenCalledTimes(1);
  });
  it("ignores a message from another address or another window", () => {
    render(<ScanSection eventId="e1" eventName="CCO Summit London" url={URL_} />);
    const frame = screen.getByTitle("Badge scanner") as HTMLIFrameElement;
    message(lead(), "https://evil.example", frame.contentWindow);
    message(lead(), "https://scan.example.app", window);
    message(lead(), "https://scan.example.app", null);
    expect(h.mutate).not.toHaveBeenCalled();
  });
});
