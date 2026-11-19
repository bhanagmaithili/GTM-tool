import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { InvitesPanel } from "./InvitesPanel";

const api = vi.hoisted(() => ({ data: {} as Record<string, unknown>, isError: false }));
vi.mock("@/shared/api/generated/events/events", () => ({ useEventInvites: () => ({ data: api.isError ? undefined : api.data, isLoading: false, isError: api.isError }) }));

const funnel = (fields: object = {}) => ({
  event_id: "e1", note: "Read only. Nothing is sent from this page.", personal_invites: [],
  stages: [
    { key: "invited", label: "Invited", count: 12, note: "People put in a sequence from this event's page." },
    { key: "responded", label: "Replied", count: 0, note: null },
    { key: "registered", label: "Registered", count: null, note: "Not read here yet. No registration list is connected." },
    { key: "attended", label: "Attended", count: null, note: null },
  ],
  ...fields,
});

describe("Invites panel", () => {
  it("shows each stage and says 'Not read here yet' for a stage with no source, never 0", () => {
    api.isError = false; api.data = funnel();
    render(<InvitesPanel eventId="e1" />);
    expect(within(screen.getByTestId("invite-stage-invited")).getByText("12")).toBeInTheDocument();
    expect(within(screen.getByTestId("invite-stage-responded")).getByText("0")).toBeInTheDocument();
    expect(within(screen.getByTestId("invite-stage-registered")).getByText("Not read here yet")).toBeInTheDocument();
    expect(within(screen.getByTestId("invite-stage-attended")).getByText("Not read here yet")).toBeInTheDocument();
    expect(screen.getByText(/Nothing is sent from this page/)).toBeInTheDocument();
  });

  it("lists the personal invites with their owner and status", () => {
    api.data = funnel({ personal_invites: [{ account_id: "a1", account_name: "Deal Co", owner: { id: "u1", name: "Dee" }, status: "open" }] });
    render(<InvitesPanel eventId="e1" />);
    expect(screen.getByText("Deal Co")).toBeInTheDocument();
    expect(screen.getByText("owner Dee")).toBeInTheDocument();
    expect(screen.getByText("open")).toBeInTheDocument();
  });

  it("shows a registered count and lists who registered, saying plainly when an address is not matched", () => {
    api.isError = false;
    api.data = funnel({
      stages: [{ key: "registered", label: "Registered", count: 3, note: "People who signed up through the event's form: 1 matched." }],
      registered: [
        { domain: "acme.example", signed_up: "2026-11-01", match: "account", account_id: "a1", account_name: "Acme Inc", tier_1: true },
        { domain: null, signed_up: "2026-11-02", match: "personal_email", account_id: null, account_name: null, tier_1: false },
        { domain: "new.example", signed_up: "2026-11-03", match: "not_matched", account_id: null, account_name: null, tier_1: false },
      ],
    });
    render(<InvitesPanel eventId="e1" />);
    expect(within(screen.getByTestId("invite-stage-registered")).getByText("3")).toBeInTheDocument();
    const list = screen.getByTestId("invite-registered-list");
    expect(within(list).getByText("Who registered (3)")).toBeInTheDocument();
    expect(within(list).getByText("Acme Inc")).toBeInTheDocument();
    expect(within(list).getByText("Tier 1")).toBeInTheDocument();
    expect(within(list).getByText("acme.example")).toBeInTheDocument();
    expect(within(list).getByText("Personal address")).toBeInTheDocument();
    expect(within(list).getByText("2026-11-02")).toBeInTheDocument();
    expect(within(list).getByText("Not matched")).toBeInTheDocument();
    expect(list.textContent).not.toMatch(/@/);
  });

  it("has no registered list when nobody signed up", () => {
    api.isError = false; api.data = funnel();
    render(<InvitesPanel eventId="e1" />);
    expect(screen.queryByTestId("invite-registered-list")).toBeNull();
  });

  it("says so when it cannot load", () => {
    api.isError = true;
    render(<InvitesPanel eventId="e1" />);
    expect(screen.getByText("Couldn't load the invites")).toBeInTheDocument();
  });
});
