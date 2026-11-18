import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NewsletterSettings } from "./NewsletterSettings";

const api = vi.hoisted(() => ({ items: vi.fn(), change: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getListContentNewslettersQueryKey: () => ["newsletters"],
  useListContentNewsletters: () => ({ data: api.items() }),
  useChangeContentNewsletter: () => ({ mutateAsync: api.change, isPending: false }),
}));

const bulletin = { sequence_id: "s1", name: "The Beacon Bulletin", rhythm: "monthly", interval_days: null, status: "approved", delivery: { list_id: 15, sender_name: null, sender_email: null, reply_to: null, reply_mailbox: null, test_addresses: [] } };
const show = (admin: boolean) => render(<QueryClientProvider client={new QueryClient()}><NewsletterSettings admin={admin} /></QueryClientProvider>);

describe("NewsletterSettings", () => {
  beforeEach(() => {
    api.items.mockReset();
    api.change.mockReset().mockResolvedValue({});
  });

  it("an admin sets a newsletter's own list and the empty boxes stay empty (the slot's value is used)", async () => {
    api.items.mockReturnValue([bulletin]);
    show(true);
    expect(screen.getByRole("button", { name: "Save The Beacon Bulletin" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("The Beacon Bulletin: Brevo list number"), { target: { value: "159" } });
    fireEvent.change(screen.getByLabelText("The Beacon Bulletin: Test addresses (internal, comma separated)"), { target: { value: "a@beacon.li, b@beacon.li" } });
    fireEvent.click(screen.getByRole("button", { name: "Save The Beacon Bulletin" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ sequenceId: "s1", data: { list_id: 159, sender_name: "", sender_email: "", reply_to: "", reply_mailbox: "", test_addresses: ["a@beacon.li", "b@beacon.li"] } }));
  });

  it("everyone else reads it and sees no fields or save button", () => {
    api.items.mockReturnValue([bulletin]);
    show(false);
    expect(screen.getByText("Brevo list number: 15")).toBeInTheDocument();
    expect(screen.getByText("Sender name: uses the Brevo slot's value")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save/ })).not.toBeInTheDocument();
  });

  it("says how to make the first newsletter when there is none", () => {
    api.items.mockReturnValue([]);
    show(true);
    expect(screen.getByText(/Make one from the Newsletter template in Sequences/)).toBeInTheDocument();
  });
});
