import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { SignalsTab } from "./SignalsTab";

const api = vi.hoisted(() => ({
  which: [] as string[],
  items: [] as unknown[],
  dismiss: vi.fn(async () => undefined),
  attach: vi.fn(),
  add: vi.fn(async () => ({})),
  assignSignal: vi.fn(async () => ({ account_id: "a1", account_name: "NewCo", moved: 1 })),
  nudge: vi.fn(async () => ({ told: 2 })),
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/watchtower/watchtower", () => ({
  useListSignalTriage: (params: { which: string }) => {
    api.which.push(params.which);
    return { data: { items: api.items, total: api.items.length, candidates: 2, unmatched: 1, sent: 4 }, isLoading: false, error: null };
  },
  dismissSignalTriage: api.dismiss,
  attachSignalTriage: api.attach,
  assignSignalTriage: api.assignSignal,
  nudgeSignalOwners: api.nudge,
  getListSignalTriageQueryKey: () => ["triage"],
}));
vi.mock("@/shared/api/legacyAccounts", () => ({ addAccount: api.add }));
vi.mock("@/shared/api/generated/team/team", () => ({
  useListTeamMembers: () => ({
    data: [
      { id: "u-ae", name: "Pravalika", role: "ae" },
      { id: "u-sdr", name: "Sandeep", role: "sdr" },
    ],
  }),
}));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { success: vi.fn(), error: vi.fn() } }));

const lead = { id: "s1", source: "signado", person: "Jane Doe", person_url: "https://linkedin.com/in/jane", title: "VP Services", company_name: "NewCo", domain: "newco.io", type: "comment", detail: "Great post", monitor: "Rocketlane", source_url: "javascript:alert(1)", created_at: "2026-10-29T10:00:00" };

function show() {
  render(
    <TooltipProvider>
      <SignalsTab />
    </TooltipProvider>,
  );
}

describe("Signals tab", () => {
  beforeEach(() => {
    api.which = [];
    api.items = [lead];
    api.dismiss.mockClear();
    api.attach.mockReset();
    api.add.mockClear();
    api.assignSignal.mockClear();
    api.nudge.mockClear();
  });

  it("adds a candidate's company the usual way when it isn't in the CRM, then moves the signal onto it", async () => {
    const { ApiError } = await import("@/shared/api/http");
    api.attach.mockRejectedValueOnce(new ApiError(404, "Not Found", "Not in the CRM yet.")).mockResolvedValueOnce({ account_id: "a1", account_name: "NewCo", moved: 1 });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Add as account" }));
    await waitFor(() => expect(api.attach).toHaveBeenCalledTimes(2));
    expect(api.add).toHaveBeenCalledWith({ name: "NewCo", domain: "newco.io" });
  });

  it("just moves the signal when the company is an account already, and says why when it's do not target", async () => {
    const { ApiError } = await import("@/shared/api/http");
    const { toast } = await import("@/shared/ui");
    api.attach.mockResolvedValueOnce({ account_id: "a1", account_name: "NewCo", moved: 2 });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Add as account" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("NewCo is an account now, with 2 signals on it"));
    expect(api.add).not.toHaveBeenCalled();
    api.attach.mockRejectedValueOnce(new ApiError(409, "Conflict", "NewCo is marked do not target, so its signal wasn't moved onto it."));
    fireEvent.click(screen.getByRole("button", { name: "Add as account" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("NewCo is marked do not target, so its signal wasn't moved onto it."));
  });

  it("shows who, where and what, and links only to real web addresses", () => {
    show();
    expect((screen.getByRole("link", { name: "Jane Doe" }) as HTMLAnchorElement).href).toBe("https://linkedin.com/in/jane");
    expect(screen.getByText("Signado: Rocketlane")).toBeTruthy();
    expect(screen.getByText("newco.io")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "See it" })).toBeNull();
  });

  it("counts the three lists, opens on candidates and switches", () => {
    show();
    expect(api.which[api.which.length - 1]).toBe("candidate");
    expect(screen.getByRole("radio", { name: "New account candidates (2)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Unmatched (1)" }));
    expect(api.which[api.which.length - 1]).toBe("unmatched");
    fireEvent.click(screen.getByRole("radio", { name: "Sent to owners (4)" }));
    expect(api.which[api.which.length - 1]).toBe("sent");
  });

  it("assigns the suggested AE and SDR, adding the company first when we don't have it", async () => {
    const { ApiError } = await import("@/shared/api/http");
    api.items = [{ ...lead, source: "salesnav", suggested_ae: { id: "u-ae", name: "Pravalika" }, suggested_sdr: { id: "u-sdr", name: "Sandeep" } }];
    api.assignSignal.mockRejectedValueOnce(new ApiError(404, "Not Found", "Not in the CRM yet."));
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Unmatched (1)" }));
    expect(screen.getByText("AE: Pravalika")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));
    const buttons = screen.getAllByRole("button", { name: "Assign" });
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(api.assignSignal).toHaveBeenCalledTimes(2));
    expect(api.assignSignal).toHaveBeenLastCalledWith("s1", { ae_id: "u-ae", sdr_id: "u-sdr" });
    expect(api.add).toHaveBeenCalledWith({ name: "NewCo", domain: "newco.io" });
  });

  it("shows who an assigned signal went to and nudges them", async () => {
    api.items = [{ ...lead, company_id: "a1", account_name: "NewCo", ae: { id: "u-ae", name: "Pravalika" }, sdr: { id: "u-sdr", name: "Sandeep" } }];
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Sent to owners (4)" }));
    expect(screen.getByText("SDR: Sandeep")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Nudge" }));
    await waitFor(() => expect(api.nudge).toHaveBeenCalledWith("s1"));
  });

  it("dismisses a row", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(api.dismiss).toHaveBeenCalledWith("s1"));
  });

  it("says what belongs here when it's empty", () => {
    api.items = [];
    show();
    expect(screen.getByText("No new account candidates")).toBeTruthy();
  });
});
