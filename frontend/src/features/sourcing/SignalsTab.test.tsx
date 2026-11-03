import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { SignalsTab } from "./SignalsTab";

const api = vi.hoisted(() => ({ which: [] as string[], items: [] as unknown[], dismiss: vi.fn(async () => undefined), attach: vi.fn(), add: vi.fn(async () => ({})) }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/watchtower/watchtower", () => ({
  useListSignalTriage: (params: { which: string }) => {
    api.which.push(params.which);
    return { data: { items: api.items, total: api.items.length, candidates: 2, unmatched: 1 }, isLoading: false, error: null };
  },
  dismissSignalTriage: api.dismiss,
  attachSignalTriage: api.attach,
  getListSignalTriageQueryKey: () => ["triage"],
}));
vi.mock("@/shared/api/legacyAccounts", () => ({ addAccount: api.add }));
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

  it("counts both lists, opens on candidates and switches", () => {
    show();
    expect(api.which[api.which.length - 1]).toBe("candidate");
    expect(screen.getByRole("radio", { name: "New account candidates (2)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Unmatched (1)" }));
    expect(api.which[api.which.length - 1]).toBe("unmatched");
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
