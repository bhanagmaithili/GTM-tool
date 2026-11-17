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

const view = { will_create: 2, skipped: 1, no_rotation: false, items: [
  { row_id: "r1", name: "Acme", domain: "acme.com", owner: { id: "u1", name: "Ada" } },
  { row_id: "r2", name: "Globex", domain: "globex.com", owner: { id: "u2", name: "Bo" } },
  { row_id: "r3", name: "Initech", domain: null, note: "No domain, so it can't be made." },
] };

beforeEach(() => { api.data = view; api.can = true; api.create.mockClear(); });

describe("NewCompaniesPanel", () => {
  it("lists each company with its rotation owner and the reason one is left out, and makes exactly the previewed count", async () => {
    render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.getByText("Owner: Ada")).toBeInTheDocument();
    expect(screen.getByText("No domain, so it can't be made.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Make 2 accounts" }));
    await waitFor(() => expect(api.create).toHaveBeenCalledWith({ eventId: "e1", params: { expected: 2 } }));
  });

  it("says so when every company already has an account, and shows no button to someone who cannot approve", () => {
    api.data = { will_create: 0, skipped: 0, no_rotation: false, items: [] };
    const { unmount } = render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.getByText(/already has an account/)).toBeInTheDocument();
    unmount();
    api.can = false;
    render(<NewCompaniesPanel eventId="e1" />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
