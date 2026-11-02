import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { WhyNow } from "./WhyNow";

let signals: unknown;
let sourcing: unknown;
let events: unknown;
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useGetAccountSignals: () => ({ data: signals }),
  useGetAccountSourcing: () => ({ data: sourcing }),
}));
vi.mock("@/shared/api/generated/events/events", () => ({ useListAccountEvents: () => ({ data: events }) }));

const alert = { title: "Hiring spike", kind: "buying_signal", why_now: "Delivery is the bottleneck", next_step: "Call the PS lead" };
const intent = { score: 9, trend: "up", checked_at: new Date(Date.now() - 4 * 3_600_000).toISOString(), high: true, alert, signals: [{ polarity: "positive", source: "web", detail: "Press release", date: "2026-10-01", url: null, strength: 1 }] };
const show = (props: Partial<Parameters<typeof WhyNow>[0]> = {}) =>
  render(
    <MemoryRouter>
      <WhyNow accountId="a1" onEvidence={vi.fn()} {...props} />
    </MemoryRouter>,
  );

describe("WhyNow", () => {
  beforeEach(() => {
    signals = { intent: null, recotap: null, warm_intros: [] };
    sourcing = null;
    events = [];
  });

  it("says plainly when nothing has been found, with a labelled way to check", () => {
    const onCheck = vi.fn();
    show({ onCheck });

    expect(screen.getByText(/No signals yet\. Intent 1 hasn't checked this account\./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Check intent now" }));
    expect(onCheck).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Evidence/ })).not.toBeInTheDocument();
  });

  it("leaves the check out for someone who can't run it", () => {
    show();
    expect(screen.queryByRole("button", { name: "Check intent now" })).not.toBeInTheDocument();
  });

  it("shows at most 3 lines, and each says where it came from", () => {
    signals = { intent, recotap: null, warm_intros: [{ through: "Sam", to: { id: "p1", name: "Jordan Vale" }, strength: 4 }] };
    sourcing = { intent_why: "Hiring consultants", icp_why: null, created_at: "2026-08-13T00:00:00Z" };
    events = [{ id: "e1", event: "TSIA World", role: "sponsor", beacon_attending: true, upcoming: true, event_date: "2026-11-20" }];
    show();

    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText(/Intent · 4 hours ago/)).toBeInTheDocument();
    expect(screen.getByText(/^Sourcing · /)).toBeInTheDocument();
    expect(screen.getByText("2026-11-20")).toBeInTheDocument();
    expect(screen.queryByText(/Warm intro/)).not.toBeInTheDocument();
  });

  it("keeps the alert neutral: no red box", () => {
    signals = { intent, recotap: null, warm_intros: [] };
    const { container } = show();

    expect(screen.getByText("Hiring spike")).toBeInTheDocument();
    expect(container.innerHTML).not.toMatch(/danger|bg-red/);
  });

  it("opens the evidence with its count", () => {
    const onEvidence = vi.fn();
    signals = { intent, recotap: null, warm_intros: [] };
    show({ onEvidence });

    fireEvent.click(screen.getByRole("button", { name: "Evidence (2) →" }));
    expect(onEvidence).toHaveBeenCalled();
  });
});
