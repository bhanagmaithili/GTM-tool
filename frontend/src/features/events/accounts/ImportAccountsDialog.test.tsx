import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ImportAccountsDialog } from "./ImportAccountsDialog";

const api = vi.hoisted(() => ({ preview: vi.fn(), commit: vi.fn() }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  getListEventAccountsQueryKey: (id: string) => ["accounts", id],
  previewEventAccountImport: api.preview,
  commitEventAccountImport: api.commit,
}));

const preview = {
  rows: 4, matched: 3, suggested: 1, unmatched: 1, already_on_event: 0, repeats: 0, empty: 0, excluded_do_not_contact: 0, will_add: 4, will_go_to_review: 4, unowned: 1, by_group: { new_to_beacon: 2 }, lines: [],
  split: {
    considered: 4, matched: 3, not_in_crm: 1,
    groups: [{ key: "not_in_crm", label: "Not in the CRM yet", count: 1 }, { key: "new_to_beacon", label: "In the CRM, new to Beacon", count: 2 }, { key: "existing_customer", label: "Customers (Closed Won)", count: 1 }],
    flags: [{ key: "hold", label: "On hold (account or deal)", count: 1 }, { key: "loose_match", label: "Loose-name matches (suggestions only)", count: 1 }],
  },
};

describe("the import dialog", () => {
  it("shows what is in the list before anything is sent to review", async () => {
    api.preview.mockResolvedValue(preview);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ImportAccountsDialog eventId="e1" open onClose={() => {}} />
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "Company,Domain\nAcme,acme.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    const split = await screen.findByRole("region", { name: "What is in this list" });
    expect(within(split).getByText(/4 to send · 3 matched · 1 not in the CRM yet/)).toBeInTheDocument();
    expect(within(split).getByText("Customers (Closed Won)")).toBeInTheDocument();
    expect(within(split).getByText("On hold (account or deal)")).toBeInTheDocument();
    expect(within(split).getByText("Groups")).toBeInTheDocument();
    expect(within(split).getByText("Flags")).toBeInTheDocument();
    await waitFor(() => expect(api.commit).not.toHaveBeenCalled()); // a preview never sends anything
    expect(screen.getByRole("button", { name: "Send 4 to review" })).toBeInTheDocument();
  });
});
