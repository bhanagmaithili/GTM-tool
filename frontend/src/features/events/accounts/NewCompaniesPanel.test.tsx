import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NewCompaniesPanel } from "./NewCompaniesPanel";

const api = vi.hoisted(() => ({ data: null as unknown, create: vi.fn(async () => ({ created: 2, skipped: 1 })), can: true }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/session/me", () => ({ useCan: () => api.can }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  usePreviewNewEventCompanies: () => ({ data: api.data, isLoading: false }),
  getPreviewNewEventCompaniesQueryKey: () => ["new"],
  getListEventAccountsQueryKey: () => ["list"],
  useCreateNewEventCompanies: () => ({ mutateAsync: api.create }),
}));

const view = { will_create: 2, skipped: 1, queue: "Annie's sourcing review queue", items: [
  { row_id: "r1", name: "Acme", domain: "acme.com" },
  { row_id: "r2", name: "Globex", domain: "globex.com" },
  { row_id: "r3", name: "Initech", domain: null, note: "No domain, so it can't be made." },
] };

beforeEach(() => { api.data = view; api.can = true; api.create.mockClear(); });

describe("NewCompaniesPanel", () => {
  it("lists each company, says whose queue it goes to and the reason one is left out, and sends exactly the previewed count", async () => {
    render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.getByText(/would go to Annie's sourcing review queue, tagged with this event/)).toBeInTheDocument();
    expect(screen.getAllByText("Goes to review")).toHaveLength(2);
    expect(screen.getByText("No domain, so it can't be made.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send 2 to review" }));
    await waitFor(() => expect(api.create).toHaveBeenCalledWith({ eventId: "e1", params: { expected: 2 } }));
  });

  it("says so when every company already has an account, and shows no button to someone who cannot send them", () => {
    api.data = { will_create: 0, skipped: 0, queue: "Annie's sourcing review queue", items: [] };
    const { unmount } = render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.getByText(/already has an account/)).toBeInTheDocument();
    unmount();
    api.can = false;
    render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
