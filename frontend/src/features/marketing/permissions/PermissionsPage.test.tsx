import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PermissionsPage } from "./PermissionsPage";

const api = vi.hoisted(() => ({ list: vi.fn(), create: vi.fn(), setting: vi.fn(), me: vi.fn(), flip: vi.fn() }));
vi.mock("@/shared/api/generated/advocacy/advocacy", () => ({
  useListClientPermissions: (params: { status?: string }) => ({ data: api.list(params.status), isLoading: false, error: null }),
  useListCustomerAccounts: () => ({ data: [{ id: "a1", name: "Encore Co" }] }),
  useCreateClientPermission: () => ({ mutateAsync: api.create, isPending: false }),
  useGetClientPermission: () => ({ data: undefined, isLoading: true, error: null }),
  useChangeClientPermission: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetAdvocacySettings: () => ({ data: api.setting() }),
  useChangeAdvocacySettings: () => ({ mutateAsync: api.flip, isPending: false }),
  getGetClientPermissionQueryKey: (id: string) => ["permission", id],
  getListClientPermissionsQueryKey: () => ["permissions"],
  getGetAdvocacySettingsQueryKey: () => ["advocacy-settings"],
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const row = (over = {}) => ({
  id: "p1", account: { id: "a1", name: "Encore Co" }, kind: "case_study", status: "granted", recorded_status: "granted", granted_by_name: "Jo Park", granted_by_title: "VP CS", scope: null,
  granted_on: "2026-11-01", expires_on: null, evidence_url: "https://drive.example/f", notes: null, created_by: null, created_at: "2026-11-01T00:00:00", updated_at: "2026-11-01T00:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PermissionsPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Customer permissions", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([row(), row({ id: "p2", kind: "logo", status: "expired", evidence_url: null })]);
    api.create.mockReset().mockResolvedValue({ id: "p9" });
    api.flip.mockReset().mockResolvedValue({});
    api.setting.mockReset().mockReturnValue({ case_study_needs_signoff: true, ask_cooldown_days: 90 });
    api.me.mockReset().mockReturnValue({ is_admin: false, view_only: false });
  });

  it("lists each permission with its status and whether the sign-off is on file", () => {
    show();
    expect(screen.getAllByText("Encore Co")).toHaveLength(2);
    expect(screen.getAllByText("Granted").length).toBeGreaterThan(1); // the filter button and the row's tag
    expect(screen.getByText("Expired")).toBeInTheDocument();
    expect(screen.getByText(/Jo Park, VP CS · sign-off on file/)).toBeInTheDocument();
    expect(screen.getByText(/no sign-off yet/)).toBeInTheDocument();
  });

  it("shows the sign-off rule to everyone, and the tick box only to an admin", async () => {
    show();
    expect(screen.getByText(/can't be approved until the customer's sign-off is on file/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Case studies need a sign-off")).toBeNull();
  });

  it("lets an admin turn the rule off", async () => {
    api.me.mockReturnValue({ is_admin: true, view_only: false });
    show();
    await userEvent.click(screen.getByLabelText("Case studies need a sign-off"));
    expect(api.flip).toHaveBeenCalledWith({ data: { case_study_needs_signoff: false } });
  });

  it("asks for who agreed and the sign-off before saving a granted permission", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Record a permission/ }));
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "a1");
    await userEvent.selectOptions(screen.getByDisplayValue("Asked"), "granted");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("Say who at the customer agreed")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
  });
});
