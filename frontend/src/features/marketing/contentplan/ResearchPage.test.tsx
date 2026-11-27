import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ApiError } from "@/shared/api/http";
import { ResearchPage } from "./ResearchPage";

const api = vi.hoisted(() => ({ list: vi.fn(), suggest: vi.fn(), approve: vi.fn(), error: null as unknown }));
vi.mock("./researchApi", async (original) => ({
  ...(await original<typeof import("./researchApi")>()),
  useResearchList: (channel: string, state: string) => ({ data: api.error ? undefined : api.list(channel, state), isLoading: false, error: api.error }),
  useSuggest: () => ({ mutateAsync: api.suggest, isPending: false }),
  useSaveKeywords: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApprove: () => ({ mutateAsync: api.approve, isPending: false }),
  useReject: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

const item = (over = {}) => ({ run_id: "r1", channel: "Blog articles", sequence_name: "Blog", publish_on: "2026-12-09", slot_state: "in_queue", topic: "PSA billing", research: null, ...over });
const set = (state: string) => ({ id: "s1", state, keywords: [{ keyword: "psa billing", impressions: 600, clicks: 20, source: "search_console" }], min_impressions: 100, suggested_at: null, approved_by_name: null, approved_at: null });

function show(entry = "/") {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[entry]}>
          <ResearchPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("ResearchPage", () => {
  beforeEach(() => {
    cleanup();
    api.list.mockReset().mockReturnValue({ items: [item(), item({ run_id: "r2", topic: "Invoices", research: set("approved") })], channels: ["Blog articles"] });
    api.suggest.mockReset().mockResolvedValue({});
    api.approve.mockReset().mockResolvedValue({});
  });

  it("lists the planned slots with their research state, says there is no volume or difficulty, and has a Back button and dropdown filters", () => {
    show();
    expect(screen.getByRole("button", { name: /back/i })).toBeTruthy();
    expect(screen.getByText(/no search volume, difficulty or intent/i)).toBeTruthy();
    expect(screen.getAllByText("No set yet").length).toBeGreaterThan(1); // the table row and the Research dropdown option
    expect(screen.getAllByText("Approved").length).toBeGreaterThan(1);
    expect(screen.getAllByRole("combobox").length).toBe(2);
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it("asks for suggestions with the chosen options from the drawer", async () => {
    show();
    await userEvent.click(screen.getByText("PSA billing"));
    await userEvent.click(screen.getByRole("button", { name: /keywords for existing pages/i }));
    expect(api.suggest).toHaveBeenCalledWith({ runId: "r1", body: { min_impressions: 100, suggestions: 5 } });
  });

  it("only a set to review can be approved, and an approved one cannot be suggested over", async () => {
    api.list.mockReturnValue({ items: [item({ research: set("suggested") })], channels: [] });
    show();
    await userEvent.click(screen.getByText("PSA billing"));
    const approve = screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement;
    expect(approve.disabled).toBe(false);
    await userEvent.click(approve);
    expect(api.approve).toHaveBeenCalledWith({ runId: "r1", body: null });
    cleanup();
    api.list.mockReturnValue({ items: [item({ research: set("approved") })], channels: [] });
    show();
    await userEvent.click(screen.getByText("PSA billing"));
    expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: /keywords for existing pages/i }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("opens the slot's own drawer when the address names it with ?slot=", () => {
    show("/?slot=r2");
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("opens no drawer without ?slot= or when the slot is not in the list", () => {
    show();
    expect(screen.queryByRole("dialog")).toBeNull();
    cleanup();
    show("/?slot=nope");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says there is no access when the server answers 403, and a plain line for any other failure", () => {
    api.error = new ApiError(403, "Forbidden");
    show();
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
    cleanup();
    api.error = new ApiError(500, "Oops");
    show();
    expect(screen.getByText("Research didn't load")).toBeInTheDocument();
    api.error = null;
  });
});
