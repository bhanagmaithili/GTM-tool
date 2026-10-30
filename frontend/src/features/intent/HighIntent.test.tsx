import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AlertView } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { HighIntentBadge, MyHighIntent } from "./HighIntent";

const ALERT: AlertView = {
  id: "a1", domain: "acme.com", deal_id: "d1", deal_name: "Acme - Beacon", sourcing_account_id: null, kind: "buying_signal", title: "New VP of Implementation", deal_status: "Cold for 3 months", why_now: "Started this week",
  past_context: "Went cold on timing", suggested_next_step: "Email the new VP", evidence: [{ url: "https://example.org/post", label: "Post" }], contacts: [{ name: "Dana Lee", title: "VP", email: "dana@acme.com", phone: null, linkedin_url: "javascript:alert(1)" }],
  notify: "ae", intent_score: 9, trend: "rising", created_at: "2026-10-29T12:00:00Z",
};
const api = vi.hoisted(() => ({ resolve: vi.fn(async () => undefined), alert: null as AlertView | null }));
vi.mock("@/shared/api/generated/intent/intent", () => ({
  resolveIntentAlert: api.resolve,
  useGetDealIntentAlert: () => ({ data: api.alert, isLoading: false, error: null }),
}));

function show(node: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>{node}</TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("High intent", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.alert = ALERT;
  });

  it("opens the alert from the badge, and a click doesn't reach the card behind it", async () => {
    const behind = vi.fn();
    show(
      <div onClick={behind}>
        <HighIntentBadge dealId="d1" title="New VP of Implementation" />
      </div>,
    );
    fireEvent.click(screen.getByRole("button", { name: /High intent: New VP/ }));
    expect(behind).not.toHaveBeenCalled();
    expect(screen.getByText("Started this week")).toBeTruthy();
    expect(screen.getByText("Email the new VP")).toBeTruthy();
    expect((screen.getByRole("link", { name: "Post" }) as HTMLAnchorElement).href).toBe("https://example.org/post");
    expect((screen.getByRole("link", { name: "dana@acme.com" }) as HTMLAnchorElement).href).toBe("mailto:dana@acme.com");
    // Only real web addresses become links.
    expect(screen.queryByRole("link", { name: "LinkedIn" })).toBeNull();
  });

  it("marks it dealt with from the alert", async () => {
    show(<HighIntentBadge dealId="d1" title="New VP" />);
    fireEvent.click(screen.getByRole("button", { name: /High intent/ }));
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Mark as dealt with" })));
    expect(api.resolve).toHaveBeenCalledWith("a1", {});
  });

  it("lists the owner's alerts at home and opens one", () => {
    show(<MyHighIntent alerts={[ALERT]} />);
    expect((screen.getByRole("link", { name: "Open deal" }) as HTMLAnchorElement).getAttribute("href")).toBe("/deals/d1");
    fireEvent.click(screen.getByText("New VP of Implementation"));
    expect(screen.getByText("Went cold on timing")).toBeTruthy();
  });
});
