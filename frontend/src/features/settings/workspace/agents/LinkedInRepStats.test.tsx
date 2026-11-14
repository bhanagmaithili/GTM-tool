import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SendRepView } from "@/shared/api/generated/model";
import { LinkedInRepStats } from "./LinkedInRepStats";

const person = (last24: SendRepView["last24"]) => ({ user: { id: "u1", name: "Dana" }, last24 }) as unknown as SendRepView;
const ext = { window_h: 24, profile_visits: 3, connect_clicks: 2, pending_flips: 1, rows_read: 412, messages: 9, posted_ok: 300, ok_observed: 1, ok_sweep: 250, ok_connections: 0, ok_monitor: 9, ok_diag: 40, failed_requests: 2, failed_rows: 14, dropped: 0, last_ok: "2026-11-12T08:10:00Z", reported_at: "2026-11-12T08:12:00Z" };
const base = { received: 210, matched: 120, dropped: 90, top_drop: "no_such_address", suggested: 0, duplicate: 0, last_post_at: "2026-11-12T08:10:00Z", settled_watchtower: 4, settled_unchecked: 1 };

describe("A rep's last 24 hours", () => {
  it("shows one stacked line with the numbers, and the full ones when opened", () => {
    render(<LinkedInRepStats person={person({ ...base, ext })} />);
    const line = screen.getByText(/tracked 412 · synced 300 · matched 120 · dropped 90 \(no such address\) · last post/);
    expect(line).toBeTruthy();
    expect(screen.getByLabelText("Last 24 hours for Dana").textContent).toContain("3 profile visits, 2 Connect clicks, 1 Pending flips, 412 list rows, 9 messages");
    expect(screen.getByLabelText("Last 24 hours for Dana").textContent).toContain("Settled: 4 confirmed by Watchtower, 1 on the rep's word");
  });

  it("says n/a where the Watchtower is older than 0.4.8", () => {
    render(<LinkedInRepStats person={person({ ...base, ext: null })} />);
    expect(screen.getByText(/tracked n\/a · synced n\/a · matched 120/)).toBeTruthy();
    expect(screen.getByLabelText("Last 24 hours for Dana").textContent).toContain("older than 0.4.8");
  });

  it("shows nothing outside the admin view", () => {
    const { container } = render(<LinkedInRepStats person={person(undefined)} />);
    expect(container.firstChild).toBeNull();
  });
});
