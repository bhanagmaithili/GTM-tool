import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ChecklistItemView } from "@/shared/api/generated/model";
import { ChecklistPanel } from "./ChecklistPanel";

vi.mock("@/shared/api/generated/events/events", () => ({ changeEventChecklistItem: vi.fn(), commentOnEventChecklistItem: vi.fn(), generateEventChecklist: vi.fn(), getEventChecklistSuggestionsQueryKey: () => ["s"], tailorEventChecklist: vi.fn(), useEventChecklistSuggestions: () => ({ data: undefined }), useGetEventSlotStatus: () => ({ data: [], isError: false }) }));
vi.mock("./AddChecklistItemForm", () => ({ AddChecklistItemForm: () => null }));

const item = (id: string, status: string) => ({ id, label: `Task ${id}`, status, bucket: "due", required: false, owner_kind: "marketing", history: [] }) as unknown as ChecklistItemView;

describe("checklist status dropdown", () => {
  it("shows every stored status in full, and an unknown one as its own text", () => {
    const stored = [["a", "pending", "To do"], ["b", "done", "Done"], ["c", "covered_by_package", "Covered by package"], ["d", "to_buy", "To buy"], ["e", "to_ship", "To ship"], ["f", "not_needed", "Not needed"], ["g", "on_hold_by_venue", "On hold by venue"]];
    render(<QueryClientProvider client={new QueryClient()}><ChecklistPanel eventId="e1" canEdit items={stored.map(([id, status]) => item(id, status))} onChange={() => undefined} /></QueryClientProvider>);
    for (const [id, , text] of stored) expect((screen.getByLabelText(`Status of Task ${id}`) as HTMLSelectElement).selectedOptions[0]?.textContent).toBe(text);
  });
});
