import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CatchUpForRep } from "./CatchUpForRep";

const http = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: http.apiFetch }));

const people = [
  { user: { id: "u1", name: "Bhavya" } },
  { user: { id: "u2", name: "Sam" } },
];

describe("a rep's LinkedIn catch-up for Annie and admins", () => {
  beforeEach(() => {
    http.apiFetch.mockReset();
  });

  it("shows nothing until a rep is picked, then that rep's card", async () => {
    http.apiFetch.mockResolvedValue({ reported: false, invitations: 0, invitations_at: null, conversations: 0, conversations_at: null, version: null, min_version: "0.3.9", monitor_on: false, monitor_last_at: null, open_steps: [] });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <TooltipProvider>
          <CatchUpForRep people={people} />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(screen.queryByText(/LinkedIn catch-up: /)).toBeNull();
    expect(http.apiFetch).not.toHaveBeenCalled();
    await userEvent.selectOptions(screen.getByLabelText("LinkedIn catch-up for"), "u2");
    expect(await screen.findByText("LinkedIn catch-up: Sam")).toBeInTheDocument();
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up?user_id=u2");
    await userEvent.selectOptions(screen.getByLabelText("LinkedIn catch-up for"), "u1");
    expect(await screen.findByText("LinkedIn catch-up: Bhavya")).toBeInTheDocument();
  });
});
