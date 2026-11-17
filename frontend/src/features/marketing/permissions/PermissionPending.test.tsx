import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PermissionDetail } from "./PermissionDetail";

const api = vi.hoisted(() => ({ detail: vi.fn(), approve: vi.fn(), cancel: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/advocacy/advocacy", () => ({
  useGetClientPermission: () => ({ data: api.detail(), isLoading: false, error: null }),
  useChangeClientPermission: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApprovePendingChange: () => ({ mutateAsync: api.approve, isPending: false }),
  useCancelPendingChange: () => ({ mutateAsync: api.cancel, isPending: false }),
  getGetClientPermissionQueryKey: (id: string) => ["permission", id],
  getListClientPermissionsQueryKey: () => ["permissions"],
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const detail = (pending: object | null = null) => ({
  id: "p1", account: { id: "a1", name: "Encore Co" }, kind: "case_study", status: "granted", recorded_status: "granted", granted_by_name: "Jo Park", granted_by_title: null, scope: "Named case study",
  granted_on: "2026-11-01", expires_on: "2027-06-30", evidence_url: "https://drive.example/f", notes: null, created_by: null, created_at: "2026-11-01T00:00:00", updated_at: "2026-11-01T00:00:00", events: [], pending,
});
const waiting = { summary: "ends on: 2027-06-30 -> 2028-06-30", proposed_by: { id: "u1", name: "Maya" }, proposed_at: "2026-11-17T00:00:00", approver: { id: "u2", name: "Harika" }, step: "Step 2 of 3: Keeper check" };

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PermissionDetail id="p1" onClose={() => undefined} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("A permission change waiting for approval", () => {
  beforeEach(() => {
    api.approve.mockReset().mockResolvedValue({});
    api.cancel.mockReset().mockResolvedValue({});
    api.detail.mockReset().mockReturnValue(detail(waiting));
    api.me.mockReset().mockReturnValue({ id: "u2", is_admin: false });
  });

  it("shows what is proposed, the step, and that nothing changes until it is approved", () => {
    show();
    expect(screen.getByText(/A change is waiting for approval · Step 2 of 3: Keeper check/)).toBeInTheDocument();
    expect(screen.getByText("ends on: 2027-06-30 -> 2028-06-30")).toBeInTheDocument();
    expect(screen.getByText(/Harika approves this step\. Until it is approved the permission stays as it was\./)).toBeInTheDocument();
  });

  it("lets the person whose step it is approve or cancel it", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Approve this step" }));
    expect(api.approve).toHaveBeenCalledWith({ permissionId: "p1" });
    await userEvent.click(screen.getByRole("button", { name: "Cancel the change" }));
    expect(api.cancel).toHaveBeenCalledWith({ permissionId: "p1", data: {} });
  });

  it("keeps Approve away from whoever proposed it, but lets them cancel", () => {
    api.me.mockReturnValue({ id: "u1", is_admin: false });
    show();
    expect(screen.queryByRole("button", { name: "Approve this step" })).toBeNull();
    expect(screen.getByRole("button", { name: "Cancel the change" })).toBeInTheDocument();
  });

  it("shows nothing when no change is waiting", () => {
    api.detail.mockReturnValue(detail(null));
    show();
    expect(screen.queryByText(/waiting for approval/)).toBeNull();
  });
});
