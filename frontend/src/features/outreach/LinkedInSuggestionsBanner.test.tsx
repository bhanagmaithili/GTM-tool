import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Suggestion } from "@/features/settings/watchtower/catchUp";
import { LinkedInSuggestionsBanner, shortName } from "./LinkedInSuggestionsBanner";

const http = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: http.apiFetch }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const guess = (n: number, name: string, company: string | null = "Northwind Traders"): Suggestion => ({ id: `g${n}`, contact_id: `c${n}`, name, company, kind: "invite", seen_on: "2026-11-10", first_seen_at: "2026-11-11T05:00:00" });

function show(items: Suggestion[], onAnswered = vi.fn()) {
  http.apiFetch.mockImplementation(async (url: string) => (url.endsWith("/answer") ? {} : { items }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <LinkedInSuggestionsBanner onAnswered={onAnswered} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onAnswered;
}

describe("LinkedIn people to confirm", () => {
  beforeEach(() => vi.clearAllMocks());

  it("is hidden at zero", async () => {
    show([]);
    await waitFor(() => expect(http.apiFetch).toHaveBeenCalled());
    expect(screen.queryByText(/to confirm/)).toBeNull();
  });

  it("shows a first name and last initial with the company", async () => {
    show([guess(1, "Maya Patel"), guess(2, "Dana Reyes", null)]);
    expect(await screen.findByText("2 LinkedIn people to confirm")).toBeTruthy();
    expect(screen.getByText(/Maya P\. at Northwind Traders/)).toBeTruthy();
    expect(screen.getByText(/Dana R\.:/)).toBeTruthy();
    expect(screen.queryByText(/Patel/)).toBeNull();
    expect(shortName("Cher")).toBe("Cher");
  });

  it("Yes calls the answer endpoint and reads the page again", async () => {
    const onAnswered = show([guess(1, "Maya Patel")]);
    await userEvent.click(await screen.findByRole("button", { name: "Yes, Maya P." }));
    await waitFor(() => expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/suggestions/g1/answer", { method: "POST", body: JSON.stringify({ answer: "yes" }) }));
    await waitFor(() => expect(onAnswered).toHaveBeenCalled());
  });

  it("shows See all when there are more than 5", async () => {
    show(Array.from({ length: 7 }, (_, i) => guess(i, `Person${i} Last`)));
    expect(await screen.findByText("7 LinkedIn people to confirm")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Yes,/ })).toHaveLength(5);
    expect(screen.getByRole("link", { name: "See all 7" })).toBeTruthy();
  });
});
