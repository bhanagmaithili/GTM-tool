import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { savePersonalPermission } from "@/shared/api/generated/access/access";
import type { AccessView } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PersonalPermissions } from "./PersonalPermissions";

vi.mock("@/shared/api/generated/access/access", () => ({ getGetPermissionsQueryKey: () => ["access"], savePersonalPermission: vi.fn() }));

const permission = (key: string, label: string) => ({ key, label, does: "", group: "" });
const person = (id: string, name: string, role: string, personal = {}) => ({ user: { id, name }, role, personal });

const view = {
  permissions: [permission("review_sales_sourcing", "Review sales sourcing"), permission("review_partner_sourcing", "Review partner sourcing"), permission("approve_leads", "Approve leads")],
  roles: [],
  people: [person("a1", "Riley Review", "admin"), person("s1", "Sam Dialer", "sdr"), person("a2", "Parker Ops", "admin", { approve_leads: true, review_sales_sourcing: true })],
  can_edit: true,
} as unknown as AccessView;

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PersonalPermissions view={view} editable />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

const options = (label: string) => within(screen.getByRole("combobox", { name: label })).getAllByRole("option").map((option) => option.textContent);

describe("a permission for one person", () => {
  beforeEach(() => {
    vi.mocked(savePersonalPermission).mockReset().mockResolvedValue(view);
  });

  it("offers an admin only the review permissions, and only to give", () => {
    show();
    fireEvent.change(screen.getByRole("combobox", { name: "Person" }), { target: { value: "a1" } });
    expect(options("Permission")).toEqual(["Choose a permission", "Review sales sourcing", "Review partner sourcing"]);
    expect(screen.getByRole("combobox", { name: "Give or take away" })).toBeDisabled();
  });

  it("gives an admin a review permission", async () => {
    show();
    fireEvent.change(screen.getByRole("combobox", { name: "Person" }), { target: { value: "a1" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Permission" }), { target: { value: "review_sales_sourcing" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(savePersonalPermission).toHaveBeenCalledWith("a1", { capability: "review_sales_sourcing", allowed: true }));
  });

  it("offers anyone else every permission, to give or take away", () => {
    show();
    fireEvent.change(screen.getByRole("combobox", { name: "Person" }), { target: { value: "s1" } });
    expect(options("Permission")).toContain("Approve leads");
    expect(screen.getByRole("combobox", { name: "Give or take away" })).toBeEnabled();
  });

  it("starts the choice again when the person changes", () => {
    show();
    fireEvent.change(screen.getByRole("combobox", { name: "Person" }), { target: { value: "s1" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Permission" }), { target: { value: "approve_leads" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Person" }), { target: { value: "a1" } });
    expect(screen.getByRole("combobox", { name: "Permission" })).toHaveValue("");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("lets a review permission be taken back from an admin, but not the ones the server won't change", () => {
    show();
    expect(screen.getByRole("button", { name: "Put Review sales sourcing back to Parker Ops's role setting" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Put Approve leads back to Parker Ops's role setting" })).toBeNull();
  });
});
