import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { CallingSection } from "./CallingSection";

const view = {
  can_edit: true,
  tools: [
    { key: "phone", label: "Phone", on: true, launches: "As today.", connected: null },
    { key: "aircall", label: "Aircall", on: true, launches: "Rings your Aircall app.", connected: false },
  ],
  rules: [{ countries: ["US"], tool: "phone" }, { countries: ["IN"], tool: "phone" }],
  default_tool: "aircall",
  override_allowed: true,
  aircall: { connected: false, source: null, connected_at: null },
  reps: [{ user: { id: "u1", name: "Ada Rep" }, email: "ada@beacon.li", aircall_user_id: null, aircall_user_email: null, aircall_number_id: null, aircall_number: null, set_up: false }],
};
const api = vi.hoisted(() => ({ connect: vi.fn(), change: vi.fn(), check: vi.fn() }));
vi.mock("@/shared/api/generated/calling/calling", () => ({
  useGetCallingSettings: () => ({ data: view, isLoading: false, isError: false }),
  getGetCallingSettingsQueryKey: () => ["calling"],
  changeCallingSettings: api.change,
  connectAircall: api.connect,
  checkAircall: api.check,
  disconnectAircall: vi.fn(),
  mapCallingRep: vi.fn(),
}));

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CallingSection me={{} as MeRead} canEdit />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Settings > Calling (spec 54.2)", () => {
  it("shows the starting rules and an Aircall connection that's entered here only", async () => {
    api.connect.mockResolvedValue({ ok: true, detail: "Connected: 1 users and 1 numbers.", users: [], numbers: [] });
    show();
    expect(screen.getByLabelText("Countries in rule 1")).toHaveValue("US");
    expect(screen.getByLabelText("Tool for every other country")).toHaveValue("aircall");
    expect(screen.getByText("Not set up")).toBeTruthy();
    await userEvent.type(screen.getByLabelText("API ID"), "id-1");
    await userEvent.type(screen.getByLabelText("API token"), "tok-1");
    await userEvent.click(screen.getByRole("button", { name: "Connect and test" }));
    await waitFor(() => expect(api.connect).toHaveBeenCalledWith({ api_id: "id-1", api_token: "tok-1", webhook_token: null }));
    expect(screen.getByLabelText("API token")).toHaveValue("");
  });

  it("saves an edited rule", async () => {
    api.change.mockResolvedValue(view);
    show();
    const countries = screen.getByLabelText("Countries in rule 1");
    await userEvent.clear(countries);
    await userEvent.type(countries, "US, GB");
    await userEvent.click(screen.getByRole("button", { name: "Save rules" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ default_tool: "aircall", rules: [{ countries: ["US", "GB"], tool: "phone" }, { countries: ["IN"], tool: "phone" }] }));
  });
});
