import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CallButton } from "./CallButton";
import { registerDock } from "./dock/bridge";

const api = vi.hoisted(() => ({ route: vi.fn(), dial: vi.fn(), prefer: vi.fn(), link: vi.fn() }));
vi.mock("@/shared/api/generated/calling/calling", () => ({
  callRoute: api.route,
  dial: api.dial,
  dialCall: api.link,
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
    api.link.mockReset().mockResolvedValue(undefined);
    registerDock(null);
  });

  it("names the tool the rules pick and dials Aircall through the CRM", async () => {
    api.route.mockResolvedValue({ tool: "aircall", label: "Aircall", country: "GB", why: "The calling rules send GB numbers to Aircall.", fallback: null, can_choose: true });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: "Aircall is ringing your Aircall app.", dial_id: "d1" });
    const onDialed = show();
    await userEvent.click(await screen.findByRole("button", { name: /Call · Aircall/ }));
    await waitFor(() => expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: null, via: "app" }));
    expect(onDialed).toHaveBeenCalledWith({ tool: "aircall", dialId: "d1" });
  });

  it("rings in the docked Aircall phone when the rep is signed in to it, and pins Aircall's call id to the dial", async () => {
    const docked = { signedIn: () => true, open: vi.fn(), whenSignedIn: vi.fn(), dial: vi.fn(async (_phone: string, onCallId: (id: string) => void) => (onCallId("9100"), true)) };
    registerDock(docked);
    api.route.mockResolvedValue({ tool: "aircall", label: "Aircall", country: "GB", why: "", fallback: null, can_choose: false });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: "Calling from the Aircall phone in the CRM.", dial_id: "d3" });
    const onDialed = show();
    await userEvent.click(await screen.findByRole("button", { name: /Call · Aircall/ }));
    await waitFor(() => expect(onDialed).toHaveBeenCalledWith({ tool: "aircall", dialId: "d3" }));
    expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: null, via: "dock" });
    expect(docked.open).toHaveBeenCalled();
    expect(docked.dial).toHaveBeenCalledWith("+44 20 7946 0001", expect.any(Function));
    expect(api.link).toHaveBeenCalledWith("d3", { call_id: "9100" });
  });

  it("rings the Aircall app instead when the rep doesn't sign in to the docked phone in time", async () => {
    registerDock({ signedIn: () => false, open: vi.fn(), whenSignedIn: vi.fn(async () => false), dial: vi.fn() });
    api.route.mockResolvedValue({ tool: "aircall", label: "Aircall", country: "GB", why: "", fallback: null, can_choose: false });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: "Aircall is ringing your Aircall app.", dial_id: "d4" });
    show();
    await userEvent.click(await screen.findByRole("button", { name: /Call · Aircall/ }));
    await waitFor(() => expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: null, via: "app" }));
  });

  it("lets the rep pick another tool for one call, and asks when the country is unknown", async () => {
    api.route.mockResolvedValue({ tool: null, label: null, country: null, why: "We can't tell which country this number is in. Pick the tool for this call.", fallback: null, can_choose: true });
    api.dial.mockResolvedValue({ tool: "aircall", started: true, message: null, dial_id: "d2" });
    show();
    expect(await screen.findByRole("button", { name: /Call · choose/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Call with another tool" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Call with Aircall" }));
    await waitFor(() => expect(api.dial).toHaveBeenCalledWith({ prospect_id: "p1", phone: "+44 20 7946 0001", tool: "aircall", via: "app" }));
  });

  it("has no menu when reps may not choose", async () => {
    api.route.mockResolvedValue({ tool: "phone", label: "Phone", country: "US", why: "", fallback: null, can_choose: false });
    show();
    expect(await screen.findByRole("button", { name: /Call · Phone/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Call with another tool" })).toBeNull();
  });
});
