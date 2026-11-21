import { describe, expect, it } from "vitest";

import { connectionWarnings } from "./connectionWarnings";

const rows = [{ key: "g2", status: "not_connected" }, { key: "ga4", status: "connected" }, { key: "framer", status: "needs_sign_in" }] as never;

describe("connectionWarnings", () => {
  it("warns (never blocks) for a chosen source or destination whose connection is not Connected", () => {
    const sources = connectionWarnings("Research inputs", { sources: ["G2 reviews", "GA4 pages", "Call themes"] }, rows);
    expect(sources).toHaveLength(1);
    expect(sources[0]).toContain("G2 reviews is not connected yet");
    expect(connectionWarnings("Destination and publishing", { destination: "Framer" }, rows)[0]).toContain("Framer is not connected yet");
  });
  it("says nothing for an in-CRM source, a connected one, another section or while the connections are unknown", () => {
    expect(connectionWarnings("Research inputs", { sources: ["Call themes", "GA4 pages"] }, rows)).toEqual([]);
    expect(connectionWarnings("Content template", { sources: ["G2 reviews"] }, rows)).toEqual([]);
    expect(connectionWarnings("Research inputs", { sources: ["G2 reviews"] }, undefined)).toEqual([]);
  });
});
