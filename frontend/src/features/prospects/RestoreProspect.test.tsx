import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { restoreProspects } from "@/shared/api/generated/prospects/prospects";
import { RestoreProspect } from "./RestoreProspect";

vi.mock("@/shared/api/generated/prospects/prospects", () => ({ restoreProspects: vi.fn() }));
const me = vi.hoisted(() => ({ current: { id: "u-admin", is_admin: true, capabilities: [] as string[], impersonated_by: null as string | null, view_only: false } }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me.current }) }));

function renderIt() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <RestoreProspect prospectId="p-1" name="Ana Stone" />
    </QueryClientProvider>,
  );
}

describe("RestoreProspect", () => {
  beforeEach(() => {
    vi.mocked(restoreProspects).mockReset().mockResolvedValue({ restored: 1, skipped: [], waiting_on_verdict: [] } as never);
    me.current = { id: "u-admin", is_admin: true, capabilities: [], impersonated_by: null, view_only: false };
  });

  it("asks first, then restores with the reason given", async () => {
    renderIt();
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    expect(screen.getByText("Restore Ana Stone?")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Why they're coming back (optional)"), { target: { value: "Rakesh kept the account" } });
    const buttons = screen.getAllByRole("button", { name: "Restore" });
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(restoreProspects).toHaveBeenCalledWith({ ids: ["p-1"], note: "Rakesh kept the account" }));
  });

  it("is for admins only, and not while viewing as someone", () => {
    me.current = { id: "u-ae", is_admin: false, capabilities: ["review_sales_sourcing"], impersonated_by: null, view_only: false };
    const { unmount } = renderIt();
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
    unmount();
    me.current = { id: "u-admin", is_admin: true, capabilities: [], impersonated_by: "u-other", view_only: true };
    renderIt();
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
  });
});
