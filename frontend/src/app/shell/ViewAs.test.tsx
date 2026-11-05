import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { toast, TooltipProvider } from "@/shared/ui";
import { ViewAsChip } from "./ViewAs";

const impersonate = vi.hoisted(() => vi.fn());
const stopImpersonating = vi.hoisted(() => vi.fn());
const auth = vi.hoisted(() => ({ realUser: { id: "me", role: "admin" } as { id: string; role: string }, impersonatedUser: null as { id: string; name: string } | null }));
const meNow = vi.hoisted(() => ({ data: undefined as { view_only: boolean } | undefined }));
vi.mock("@/shared/session/me", () => ({ useMe: () => meNow }));
vi.mock("@/shared/session/auth", () => ({
  useAuth: () => ({ realUser: auth.realUser, impersonatedUser: auth.impersonatedUser, isImpersonating: Boolean(auth.impersonatedUser), impersonate, stopImpersonating }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({
  useListTeamMembers: () => ({
    isLoading: false,
    data: [
      { id: "me", name: "Ada Admin", email: "ada@beacon.li", role: "admin" },
      { id: "u2", name: "Sam Rep", email: "sam@beacon.li", role: "sdr" },
      { id: "u3", name: "Sarthak Owner", email: "owner@beacon.li", role: "superadmin" },
      { id: "u4", name: "Alex Seller", email: "alex@beacon.li", role: "ae" },
    ],
  }),
}));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

function Where() {
  const { pathname, search } = useLocation();
  return <output data-testid="where">{`${pathname}${search}`}</output>;
}

function show(at = "/deals") {
  render(
    <MemoryRouter initialEntries={[at]}>
      <TooltipProvider>
        <ViewAsChip />
        <Where />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const chip = () => screen.getByRole("button", { name: /^Viewing:/ });

describe("the Viewing chip", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    auth.realUser = { id: "me", role: "admin" };
    auth.impersonatedUser = null;
  });

  it("isn't there for someone who can't view as anyone", () => {
    auth.realUser = { id: "me", role: "ae" };
    show();
    expect(screen.queryByRole("button", { name: /^Viewing:/ })).not.toBeInTheDocument();
  });

  it("says it's you until you pick someone", () => {
    show();
    expect(chip()).toHaveTextContent("Viewing: me");
    expect(chip()).not.toHaveTextContent("read-only");
  });

  it("offers only the people the server lets this admin view as", async () => {
    show();
    await userEvent.click(chip());
    expect(screen.getByText("Sam Rep")).toBeInTheDocument();
    expect(screen.queryByText("Sarthak Owner")).not.toBeInTheDocument();
    expect(screen.queryByText("Ada Admin")).not.toBeInTheDocument();
    expect(screen.queryByText("Back to me")).not.toBeInTheDocument();
  });

  it("asks an admin why, as the server requires, and says why when the server refuses", async () => {
    impersonate.mockRejectedValue(new ApiError(403, "Forbidden", "This view-as session can't start."));
    show();
    await userEvent.click(chip());
    expect(screen.getByRole("button", { name: /Sam Rep/ })).toBeDisabled();

    await userEvent.type(screen.getByLabelText("Why are you viewing as them?"), "Checking her pipeline");
    await userEvent.click(screen.getByRole("button", { name: /Sam Rep/ }));

    expect(impersonate).toHaveBeenCalledWith("u2", "Checking her pipeline");
    expect(toast.error).toHaveBeenCalledWith("This view-as session can't start.");
    expect(await screen.findAllByText("View")).toHaveLength(2);
  });

  it("doesn't ask an owner why, and offers them the other owners", async () => {
    auth.realUser = { id: "me", role: "superadmin" };
    impersonate.mockResolvedValue(undefined);
    show();
    await userEvent.click(chip());
    expect(screen.queryByLabelText("Why are you viewing as them?")).not.toBeInTheDocument();
    expect(screen.getByText("Sarthak Owner")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Sam Rep/ }));
    expect(impersonate).toHaveBeenCalledWith("u2", "");
  });

  it("says you can edit while viewing as someone only when the server lets you (Rakesh)", () => {
    auth.realUser = { id: "me", role: "superadmin" };
    auth.impersonatedUser = { id: "u2", name: "Sam Rep" };
    meNow.data = { view_only: false };
    show();
    expect(chip()).toHaveTextContent("Viewing: Sam Rep · can edit");
    meNow.data = undefined;
  });

  it("names who you're viewing as, and goes back or on to someone else from there", async () => {
    auth.realUser = { id: "me", role: "superadmin" };
    auth.impersonatedUser = { id: "u2", name: "Sam Rep" };
    impersonate.mockResolvedValue(undefined);
    show();
    expect(chip()).toHaveTextContent("Viewing: Sam Rep · read-only");

    await userEvent.click(screen.getByRole("button", { name: "Exit" }));
    expect(stopImpersonating).toHaveBeenCalledTimes(1);

    await userEvent.click(chip());
    expect(screen.queryByRole("button", { name: /Sam Rep.*View/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back to me" }));
    expect(stopImpersonating).toHaveBeenCalledTimes(2);

    await userEvent.click(screen.getByRole("button", { name: /Alex Seller/ }));
    expect(impersonate).toHaveBeenCalledWith("u4", "");
  });

  it("opens a link to someone's day without starting a session, and goes back by dropping it", async () => {
    show("/my-day?person=u2&tab=do");
    expect(impersonate).not.toHaveBeenCalled();
    expect(chip()).toHaveTextContent("Viewing: Sam Rep's day · read-only");

    await userEvent.click(chip());
    await userEvent.click(screen.getByRole("button", { name: "Back to me" }));

    expect(stopImpersonating).not.toHaveBeenCalled();
    expect(screen.getByTestId("where")).toHaveTextContent("/my-day?tab=do");
    expect(chip()).toHaveTextContent("Viewing: me");
  });

  it("takes no notice of a person in the address of another page, or of your own id", () => {
    show("/deals?person=u2");
    expect(chip()).toHaveTextContent("Viewing: me");
  });

  it("says it's you when a link to your own day is opened", () => {
    show("/my-day?person=me");
    expect(chip()).toHaveTextContent("Viewing: me");
    expect(chip()).not.toHaveTextContent("read-only");
  });
});
