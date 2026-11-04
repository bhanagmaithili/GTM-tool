import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CallButton } from "./CallButton";

const api = vi.hoisted(() => ({ route: vi.fn(), dial: vi.fn(), prefer: vi.fn() }));
vi.mock("@/shared/api/generated/calling/calling", () => ({
  callRoute: api.route,
  dial: api.dial,
  setCallPreference: api.prefer,
  getCallRouteQueryKey: (params: object) => ["route", params],
}));

function show(onDialed = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CallButton prospectId="p1" phone="+44 20 7946 0001" onDialed={onDialed} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return onDialed;
}

describe("The Call button (spec 54.3)", () => {
  beforeEach(() => {
    api.route.mockReset();
    api.dial.mockReset();
  });

  it("names the tool the rules pick and dials Aircall through the CRM", async () => {
    api.route.mockResolvedValue({ tool: "aircall", label: "Aircall", country: "GB", why: "The calling rules send GB numbers to Aircall.", fallback: null, can_choose: true });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: "Aircall is ringing your Aircall app.", dial_id: "d1" });
    const onDialed = show();
    await userEvent.click(await screen.findByRole("button", { name: /Call · Aircall/ }));
    await waitFor(() => expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: null }));
    expect(onDialed).toHaveBeenCalledWith({ tool: "aircall", dialId: "d1" });
  });

  it("lets the rep pick another tool for one call, and asks when the country is unknown", async () => {
    api.route.mockResolvedValue({ tool: null, label: null, country: null, why: "We can't tell which country this number is in. Pick the tool for this call.", fallback: null, can_choose: true });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: null, dial_id: "d2" });
    show();
    expect(await screen.findByRole("button", { name: /Call · choose/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Call with another tool" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Call with Aircall" }));
    await waitFor(() => expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: "aircall" }));
  });

  it("has no menu when reps may not choose", async () => {
    api.route.mockResolvedValue({ tool: "phone", label: "Phone", country: "US", why: "", fallback: null, can_choose: false });
    show();
    expect(await screen.findByRole("button", { name: /Call · Phone/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Call with another tool" })).toBeNull();
  });
});
