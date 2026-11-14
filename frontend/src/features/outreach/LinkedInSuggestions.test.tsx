import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Suggestion } from "@/features/settings/watchtower/catchUp";
import { TooltipProvider } from "@/shared/ui";
import { LinkedInSuggestions } from "./LinkedInSuggestions";

const http = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: http.apiFetch }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const maya: Suggestion = {
  id: "g1", contact_id: "c1", name: "Maya Patel", company: "Northwind Traders", kind: "invite", seen_on: "2026-11-10", first_seen_at: "2026-11-11T05:00:00",
  read: { name: "Maya P.", headline: "VP Services at Northwind Traders", company: "Northwind Traders", linkedin_url: "https://www.linkedin.com/in/maya-patel", kind_label: "seen as a pending invitation", seen_on: "2026-11-10" },
  crm: { id: "c1", name: "Maya Patel", title: "VP Delivery", company: "Northwind Traders", account_id: "a1", crm_path: "/prospects/c1", linkedin_url: "https://www.linkedin.com/in/mayapatel1" },
  why: { name_matches: true, company_matches: true },
}; // prettier-ignore
const omar: Suggestion = {
  ...maya, id: "g2", contact_id: "c2", name: "Omar Fall", company: null, kind: "message",
  read: { name: "Omar Fall", headline: null, company: null, linkedin_url: null, kind_label: "seen in a message", seen_on: "2026-11-09" },
  crm: { id: "c2", name: "Omar Fall", title: null, company: null, account_id: null, crm_path: "/prospects/c2", linkedin_url: null },
  why: { name_matches: true, company_matches: false },
}; // prettier-ignore

function show(items: Suggestion[], onAnswered = vi.fn()) {
  http.apiFetch.mockImplementation(async (url: string) => (url.endsWith("/answer") ? {} : { items }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <TooltipProvider>
          <ul>
            <LinkedInSuggestions onAnswered={onAnswered} />
          </ul>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onAnswered;
}

describe("Is this them? cards", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows nothing at zero", async () => {
    show([]);
    await waitFor(() => expect(http.apiFetch).toHaveBeenCalled());
    expect(screen.queryByText(/to confirm/)).toBeNull();
  });

  it("shows both sides, the why line and the links", async () => {
    show([maya]);
    expect(await screen.findByText("1 person to confirm: is this them?")).toBeInTheDocument();
    const card = screen.getByRole("listitem", { name: "Is this Maya Patel?" });
    expect(within(card).getByText("What Watchtower read on LinkedIn")).toBeInTheDocument();
    expect(within(card).getByText("Who in the CRM we think it is")).toBeInTheDocument();
    expect(within(card).getByText("VP Services at Northwind Traders")).toBeInTheDocument();
    expect(within(card).getByText(/Seen as a pending invitation on /)).toBeInTheDocument();
    expect(within(card).getByText("VP Delivery")).toBeInTheDocument();
    expect(within(card).getByText(/The name matches\. The LinkedIn headline mentions Northwind Traders\. Seen on /)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Maya Patel" })).toHaveAttribute("href", "/prospects/c1");
    expect(within(card).getByRole("link", { name: "LinkedIn profile of Maya P." })).toHaveAttribute("href", "https://www.linkedin.com/in/maya-patel");
    expect(within(card).getByRole("link", { name: "LinkedIn profile of Maya Patel" })).toHaveAttribute("href", "https://www.linkedin.com/in/mayapatel1");
    expect(within(card).getByText("Are you okay with it?")).toBeInTheDocument();
  });

  it("gives no LinkedIn link for a member id and says so", async () => {
    show([omar]);
    const card = await screen.findByRole("listitem", { name: "Is this Omar Fall?" });
    expect(within(card).getByText("No public profile address read.")).toBeInTheDocument();
    expect(within(card).queryAllByRole("link", { name: /LinkedIn profile/ })).toHaveLength(0);
    expect(within(card).getByText(/Seen in a message on /)).toBeInTheDocument();
    expect(within(card).queryByText(/headline mentions/)).toBeNull();
  });

  it("shows what they wrote, with the 14-day copy, only when something is held", async () => {
    show([{ ...maya, held: [{ label: "Today", text: "Thanks, send the deck" }] }, omar]);
    const card = await screen.findByRole("listitem", { name: "Is this Maya Patel?" });
    expect(within(card).getByText("What they wrote")).toBeInTheDocument();
    expect(within(card).getByText("Thanks, send the deck")).toBeInTheDocument();
    expect(within(card).getByText(/kept here for up to 14 days until you answer; Yes saves it to their timeline, No deletes it/)).toBeInTheDocument();
    expect(within(screen.getByRole("listitem", { name: "Is this Omar Fall?" })).queryByText("What they wrote")).toBeNull();
  });

  it("Yes and No call the answer endpoint and read the page again", async () => {
    const onAnswered = show([maya, omar]);
    await userEvent.click(await screen.findByRole("button", { name: "Yes, Maya Patel" }));
    await waitFor(() => expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/suggestions/g1/answer", { method: "POST", body: JSON.stringify({ answer: "yes" }) }));
    await waitFor(() => expect(onAnswered).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: "No, Omar Fall" }));
    await waitFor(() => expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/suggestions/g2/answer", { method: "POST", body: JSON.stringify({ answer: "no" }) }));
  });
});
