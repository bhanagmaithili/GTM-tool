import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AccountEvents } from "./AccountEvents";

const state = vi.hoisted(() => ({ data: [] as unknown[] }));
vi.mock("@/shared/api/generated/events/events", () => ({ useListAccountEvents: () => ({ data: state.data }) }));

const item = { id: "1", event_id: "e", event: "TSIA World", edition_year: 2026, role: "sponsor", event_date: "2026-11-20", location: "Las Vegas", source_url: "https://tsia.example", confirmed: true, beacon_attending: true, upcoming: true };

describe("Account events", () => {
  it("has no panel with nothing to say", () => {
    state.data = [];
    const { container } = render(<AccountEvents accountId="a" />);
    expect(container.firstChild).toBeNull();
  });

  it("splits what's coming from what's past, and flags what isn't confirmed", () => {
    state.data = [item, { ...item, id: "2", edition_year: 2024, role: "speaker", upcoming: false, beacon_attending: false, confirmed: false, source_url: "javascript:alert(1)" }];
    render(<AccountEvents accountId="a" />);
    expect(screen.getByRole("heading", { name: "Coming up" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Past" })).toBeTruthy();
    expect(screen.getByText("TSIA World 2026")).toBeTruthy();
    expect(screen.getByText("Sponsor")).toBeTruthy();
    expect(screen.getByText("We're going")).toBeTruthy();
    expect(screen.getByText("Not confirmed")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Source" })).toHaveLength(1);
  });
});
