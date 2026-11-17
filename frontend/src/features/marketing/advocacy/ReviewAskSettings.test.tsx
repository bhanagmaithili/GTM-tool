import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { previewLink, ReviewAskSettings } from "./ReviewAskSettings";

const api = vi.hoisted(() => ({ fetch: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const view = (over = {}) => ({ monthly_on: false, send_on: false, agent_on: false, won_rule_on: true, won_days: 90, links: { g2: "https://www.g2.com/products/beacon/reviews?utm_old=1" }, slot_ready: false, standard_wording: "Hi {name}, please review us: {link}", ...over });

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ReviewAskSettings />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("ReviewAskSettings", () => {
  beforeEach(() => {
    api.fetch.mockReset();
    api.me.mockReturnValue({ is_admin: true });
    api.fetch.mockImplementation(async (_url: string, init: { method: string; body?: string }) => (init.method === "PUT" ? view(JSON.parse(init.body ?? "{}")) : view()));
  });

  it("turns the monthly check on through the settings endpoint", async () => {
    show();
    await userEvent.click(await screen.findByRole("switch", { name: "Monthly check" }));
    expect(api.fetch).toHaveBeenCalledWith("/api/v2/advocacy/review-asks/settings", expect.objectContaining({ method: "PUT", body: JSON.stringify({ monthly_on: true }) }));
  });

  it("switches the Closed Won rule off and saves a different number of days", async () => {
    show();
    expect(await screen.findByRole("spinbutton", { name: "Days since the deal was won" })).toHaveValue(90);
    const input = screen.getByRole("spinbutton", { name: "Days since the deal was won" });
    await userEvent.clear(input);
    await userEvent.type(input, "45");
    await userEvent.click(screen.getByRole("button", { name: "Save days" }));
    expect(api.fetch).toHaveBeenCalledWith("/api/v2/advocacy/review-asks/settings", expect.objectContaining({ method: "PUT", body: JSON.stringify({ won_days: 45 }) }));
    await userEvent.click(screen.getByRole("switch", { name: "Closed Won rule" }));
    expect(api.fetch).toHaveBeenCalledWith("/api/v2/advocacy/review-asks/settings", expect.objectContaining({ method: "PUT", body: JSON.stringify({ won_rule_on: false }) }));
  });

  it("asks for confirmation before sending is turned on, and does nothing until it is given", async () => {
    show();
    await userEvent.click(await screen.findByRole("switch", { name: "Sending" }));
    expect(screen.getByText(/held until Rakesh approves/i)).toBeInTheDocument();
    expect(api.fetch).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "PUT" }));
    await userEvent.click(screen.getByRole("button", { name: "Turn sending on" }));
    expect(api.fetch).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "PUT", body: JSON.stringify({ send_on: true }) }));
  });

  it("is read-only for someone who is not an admin", async () => {
    api.me.mockReturnValue({ is_admin: false });
    show();
    expect(await screen.findByRole("switch", { name: "Monthly check" })).toBeDisabled();
    expect(screen.getByText(/Read only/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("shows the tracked link a customer would get, with the site as its source", async () => {
    show();
    expect(await screen.findByText(/utm_source=g2/)).toBeInTheDocument();
    expect(previewLink("https://x.example/r?utm_old=1&a=b", "capterra")).toBe("https://x.example/r?a=b&utm_source=capterra&utm_medium=review_ask&utm_campaign=review_ask");
  });

  it("previews the standard wording without making anything", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Preview the standard wording" }));
    expect(screen.getByText(/please review us/)).toBeInTheDocument();
    expect(api.fetch).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "POST" }));
  });
});
