import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { toast, TooltipProvider } from "@/shared/ui";
import { ViewAsPersonDialog } from "./ViewAs";

const impersonate = vi.hoisted(() => vi.fn());
const auth = vi.hoisted(() => ({ realUser: { id: "me", role: "admin" } as { id: string; role: string } }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ realUser: auth.realUser, impersonate }) }));
vi.mock("@/shared/api/generated/team/team", () => ({
  useListTeamMembers: () => ({
    isLoading: false,
    data: [
      { id: "me", name: "Ada Admin", email: "ada@beacon.li", role: "admin" },
      { id: "u2", name: "Sam Rep", email: "sam@beacon.li", role: "sdr" },
      { id: "u3", name: "Sarthak Owner", email: "owner@beacon.li", role: "superadmin" },
    ],
  }),
}));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

function show() {
  render(
    <TooltipProvider>
      <ViewAsPersonDialog open onOpenChange={vi.fn()} />
    </TooltipProvider>,
  );
}

describe("View as a teammate", () => {
  beforeEach(() => vi.clearAllMocks());

  it("offers only the people the server lets this admin view as", () => {
    show();
    expect(screen.getByText("Sam Rep")).toBeInTheDocument();
    expect(screen.queryByText("Sarthak Owner")).not.toBeInTheDocument();
    expect(screen.queryByText("Ada Admin")).not.toBeInTheDocument();
  });

  it("says why when the server refuses, instead of doing nothing", async () => {
    impersonate.mockRejectedValue(new ApiError(403, "Forbidden", "This view-as session can't start."));
    show();

    await userEvent.type(screen.getByLabelText("Why are you viewing as them?"), "Checking her pipeline");
    await userEvent.click(screen.getByText("Sam Rep"));

    expect(impersonate).toHaveBeenCalledWith("u2", "Checking her pipeline");
    expect(toast.error).toHaveBeenCalledWith("This view-as session can't start.");
    expect(await screen.findAllByText("View")).toHaveLength(1);
  });
});
