import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DocumentView } from "@/shared/api/generated/model";
import { DocumentsPanel } from "./DocumentsPanel";
import { EditDetailsDialog } from "./EditDetailsDialog";
import { DOC_KIND_LABELS } from "./labels";

const api = vi.hoisted(() => ({ update: vi.fn(async () => ({})), link: vi.fn(async () => ({})), archive: vi.fn(async () => ({})) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada" }, { id: "u2", name: "Bo" }] }) }));
vi.mock("@/shared/api/generated/events/events", () => ({ updateCrmEvent: api.update, linkEventDocument: api.link, archiveEventDocument: api.archive }));

const LONG = "Example-Summit-2026-Sponsorship-Agreement-and-Booth-Order-Final-Signed-Version-3-with-Appendix-and-Floor-Plan.pdf";
const doc = (id: string, kind: string, filename = `File ${id}`): DocumentView => ({ id, kind, filename, url: `https://drive.example/${id}`, created_at: "2026-11-10T10:00:00Z", uploaded_by_name: "Priya Rao" }) as DocumentView;

const event = { id: "e1", name: "London Summit", location: "ExCeL", city: "London", organiser: "Example Organiser Worldwide Incorporated", date_start: "2026-12-01", date_end: "2026-12-03", expected_cost_cents: 3350000, currency: "USD", owner: { id: "gone-0000-1111", name: "Bhavya Chandrasekharan" }, status: "Quoted", type: "tradeshow" };

beforeEach(() => { api.update.mockClear(); api.link.mockClear(); api.archive.mockClear(); });

describe("Documents panel", () => {
  it("shows every document kind in full in the Kind select, Order included", () => {
    render(<DocumentsPanel eventId="e1" canEdit documents={[]} onChange={vi.fn()} />);
    const texts = Array.from((screen.getByLabelText("Kind") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(texts).toEqual(Object.values(DOC_KIND_LABELS));
    expect(texts).toContain("Order");
  });

  it("wraps a long file name and groups documents by kind with counts", () => {
    render(<DocumentsPanel eventId="e1" canEdit documents={[doc("1", "quote", LONG), doc("2", "quote"), doc("3", "order"), doc("4", "sponsorship_deck")]} onChange={vi.fn()} />);
    expect(screen.getByRole("link", { name: LONG }).closest("div")?.className).toMatch(/break-words/);
    expect(screen.getByText("Quote (2)")).toBeInTheDocument();
    expect(screen.getByText("Order (1)")).toBeInTheDocument();
    expect(screen.getByText("Sponsorship deck (1)")).toBeInTheDocument();
    expect(screen.getByText("4 documents")).toBeInTheDocument();
  });

  it("has labelled fields, and rejects a link that is not https with a clear message", async () => {
    render(<DocumentsPanel eventId="e1" canEdit documents={[]} onChange={vi.fn()} />);
    for (const label of ["Kind", "File name", "Drive link"]) expect(screen.getByLabelText(label)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("File name"), { target: { value: "Quote.pdf" } });
    fireEvent.change(screen.getByLabelText("Drive link"), { target: { value: "http://drive.example/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Attach document" }));
    expect(await screen.findByText(/must start with https:\/\//)).toBeInTheDocument();
    expect(api.link).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Drive link"), { target: { value: "https://drive.example/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Attach document" }));
    await waitFor(() => expect(api.link).toHaveBeenCalledWith("e1", { kind: "quote", filename: "Quote.pdf", url: "https://drive.example/x" }));
  });

  it("archives only after a confirmation, with a labelled button", async () => {
    render(<DocumentsPanel eventId="e1" canEdit documents={[doc("1", "quote", "Quote.pdf")]} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Archive Quote.pdf" }));
    expect(api.archive).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, archive Quote.pdf" }));
    await waitFor(() => expect(api.archive).toHaveBeenCalledWith("e1", "1"));
  });

  it("has no form for a read-only person, and says when there is nothing", () => {
    render(<DocumentsPanel eventId="e1" canEdit={false} documents={[]} onChange={vi.fn()} />);
    expect(screen.getByText(/No documents attached yet/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Drive link")).toBeNull();
  });
});

describe("Edit details dialog layout and owner", () => {
  it("shows an owner who is not in the team list by name, never 'No owner', and does not send them when untouched", async () => {
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    const owner = screen.getByLabelText("Owner") as HTMLSelectElement;
    expect(owner.selectedOptions[0]?.textContent).toBe("Bhavya Chandrasekharan");
    expect(screen.getByText("Bhavya Chandrasekharan (not in the team list)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("City"), { target: { value: "Paris" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(api.update).toHaveBeenCalled());
    expect(api.update).toHaveBeenCalledWith("e1", { city: "Paris" });
  });

  it("falls back to 'Current owner' when the event gives no name", () => {
    render(<EditDetailsDialog eventId="e1" event={{ ...event, owner: { id: "abcdef12-0000", name: "" } } as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    expect((screen.getByLabelText("Owner") as HTMLSelectElement).selectedOptions[0]?.textContent).toBe("Current owner (abcdef12)");
  });

  it("is one column with a label on every field", () => {
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    const form = screen.getByLabelText("Owner").closest("form") as HTMLElement;
    expect(form.className).toMatch(/flex-col/);
    expect(form.className).not.toMatch(/grid-cols/);
    for (const label of ["Start date", "End date", "Location", "City", "Organiser", "Owner", "Expected cost", "Currency"]) expect(within(form).getByLabelText(label)).toBeInTheDocument();
    expect((screen.getByLabelText("Currency") as HTMLSelectElement).selectedOptions[0]?.textContent).toBe("USD");
  });

  it("shows the end-date message next to the field as soon as it is wrong", () => {
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2026-11-01" } });
    expect(screen.getByText("The end date is before the start date")).toBeInTheDocument();
  });

  it("shows an error from the API inside the dialog", async () => {
    api.update.mockRejectedValueOnce(Object.assign(new Error("Event not found"), { name: "ApiError" }));
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("City"), { target: { value: "Paris" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/save|not found/i);
  });

  it("asks before closing with unsaved edits", () => {
    const onClose = vi.fn();
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={onClose} onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("City"), { target: { value: "Paris" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    expect(onClose).toHaveBeenCalled();
  });
});
