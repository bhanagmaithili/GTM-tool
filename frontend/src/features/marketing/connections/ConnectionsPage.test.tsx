import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { ConnectionsPage } from "./ConnectionsPage";
import { visible } from "./connections";

const caps = (on: string[]) => ["read", "draft", "schedule", "post", "live"].map((key) => ({ key, label: { read: "Read data", draft: "Create a draft", schedule: "Schedule", post: "Post", live: "Detect that it is live" }[key], available: on.includes(key) }));
const ITEMS = [
  { key: "search_console", tool: "Search Console", kind: "source", account: "sc-domain:beacon.li", status: "connected", note: null, last_sync: "2026-11-20T09:00:00Z", used_by: ["Blog articles"], capabilities: caps(["read"]) },
  { key: "framer", tool: "Framer (website)", kind: "destination", account: null, status: "needs_sign_in", note: "Framer refused the key (401).", last_sync: null, used_by: [], capabilities: caps(["draft", "live"]) },
  { key: "google_ads", tool: "Google Ads", kind: "ads", account: "1234567890", status: "not_connected", note: "Nothing saved yet.", last_sync: null, used_by: [], capabilities: caps(["read"]) },
];
const state: { error: boolean; me: { role: string; is_admin: boolean; capabilities: string[] } } = { error: false, me: { role: "ceo", is_admin: true, capabilities: [] } };
vi.mock("@/shared/api/generated/me/me", () => ({ useGetWorkTimezone: () => ({ data: { work_timezone: "Asia/Kolkata" } }) })); // the person's Work time zone, the source the page uses
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/shared/api/generated/marketing-connections/marketing-connections", () => ({
  useListMarketingConnections: () => (state.error ? { data: undefined, isLoading: false, error: new ApiError(403, "Forbidden") } : { data: { items: ITEMS }, isLoading: false, error: null }),
}));

const show = () => render(<MemoryRouter initialEntries={["/marketing/workflows/connections"]}><Routes><Route path="/marketing/workflows/connections" element={<ConnectionsPage />} /><Route path="/marketing" element={<p>Marketing home</p>} /></Routes></MemoryRouter>);

describe("ConnectionsPage", () => {
  it("groups by kind with status, account, last sync, who uses it, and greys what is not available", () => {
    state.error = false;
    show();
    for (const name of ["Research sources", "Destinations", "Ad platforms"]) expect(screen.getByRole("region", { name })).toBeInTheDocument();
    const table = within(screen.getAllByRole("table")[0]);
    expect(table.getByText("Connected")).toBeInTheDocument();
    expect(table.getByText("Nov 20, 2:30 PM IST")).toBeInTheDocument(); // 09:00 UTC in the work zone, the zone named
    expect(within(screen.getAllByRole("table")[1]).getByText("Needs sign-in")).toBeInTheDocument();
    expect(screen.getByText("Framer refused the key (401).")).toBeInTheDocument();
    expect(screen.getByText("sc-domain:beacon.li")).toBeInTheDocument();
    expect(screen.getByText("Blog articles")).toBeInTheDocument();
    expect(screen.getByText("Google Ads customer")).toBeInTheDocument();
    expect(screen.getByText("1234567890")).toBeInTheDocument(); // a bare id says what it is
    const framer = within(screen.getByRole("list", { name: "What Framer (website) can do" }));
    expect(framer.getByText("Schedule").closest("li")).toHaveAttribute("aria-disabled", "true");
    expect(framer.getByText("Create a draft").closest("li")).toHaveAttribute("aria-disabled", "false");
    expect(screen.getByRole("link", { name: /Back/ })).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull(); // status only: nothing to press, nothing to save
  });

  it("filters by kind and by status with dropdowns, and says so when nothing matches", () => {
    state.error = false;
    show();
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "ads" } });
    expect(screen.getByText("Google Ads")).toBeInTheDocument();
    expect(screen.queryByText("Search Console")).toBeNull();
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "connected" } });
    expect(screen.getByText("Nothing matches")).toBeInTheDocument();
    expect(visible(ITEMS as never, "all", "connected")).toHaveLength(1);
  });

  it("sends anyone who is not a marketing admin back to Marketing, and lets Raghav in by his grant", () => {
    state.error = false;
    state.me = { role: "marketing_head", is_admin: false, capabilities: ["marketing_workspace"] };
    show();
    expect(screen.getByText("Marketing home")).toBeInTheDocument();
    state.me = { role: "marketing_head", is_admin: false, capabilities: ["marketing_workspace", "marketing_admin"] };
    show();
    expect(screen.getAllByRole("region").length).toBe(3);
    state.me = { role: "ceo", is_admin: true, capabilities: [] };
  });

  it("says there is no access when the server answers 403", () => {
    state.error = true;
    show();
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
  });
});
