import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DebriefPanel } from "./DebriefPanel";
import DuringPage from "./DuringPage";
import { GuestsPanel } from "./GuestsPanel";

const api = vi.hoisted(() => ({
  debrief: {} as Record<string, unknown>,
  guests: {} as Record<string, unknown>,
  choices: {} as Record<string, unknown>,
  edit: vi.fn(),
  editGuest: vi.fn(),
  guestPending: { isPending: false, variables: undefined as unknown },
  toastError: vi.fn(),
}));
vi.mock("./api", () => ({
  useDebrief: () => api.debrief,
  useGuests: () => api.guests,
  useEventChoices: () => api.choices,
  useEditLead: () => ({ mutate: api.edit, isPending: false }),
  useEditGuest: () => ({ mutate: api.editGuest, ...api.guestPending }),
  useDecideSuggestion: () => ({ mutate: vi.fn() }),
  useLogTouch: () => ({ mutate: vi.fn() }),
  useCapture: () => ({ mutate: vi.fn(), isPending: false }),
  useRunDebrief: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: [], isError: false }) }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { error: api.toastError, success: vi.fn() } }));

const lead = (fields: object) => ({ lead_id: "l1", name: "Cy Foe", status: "pending", rating: "hot", outcome: null, next_step: null, next_step_due: null, ...fields });
const ok = (data: unknown) => ({ data, isLoading: false, isError: false, error: null, refetch: vi.fn() });
const failed = () => ({ data: undefined, isLoading: false, isError: true, error: new Error("x"), refetch: vi.fn() });
const debriefOf = (leads: object[]) => ok({ event_id: "e1", leads, counts: { total: leads.length }, agent_ready: false });

beforeEach(() => {
  vi.clearAllMocks();
  api.guestPending = { isPending: false, variables: undefined };
});

describe("Debrief selects tell the truth", () => {
  it("shows an off-list rating and outcome as real text, not Hot or Open", () => {
    api.debrief = debriefOf([lead({ rating: "lukewarm", outcome: "odd_outcome" })]);
    render(<DebriefPanel eventId="e1" />);
    const rating = screen.getByLabelText("Rating for Cy Foe") as HTMLSelectElement;
    const outcome = screen.getByLabelText("Outcome for Cy Foe") as HTMLSelectElement;
    expect(rating.value).toBe("lukewarm");
    expect(rating.selectedOptions[0].textContent).toBe("Lukewarm");
    expect(outcome.value).toBe("odd_outcome");
    expect(outcome.selectedOptions[0].textContent).toBe("Odd outcome");
  });

  it("sends only what the person changed: an untouched off-list field is never in the PATCH", () => {
    api.debrief = debriefOf([lead({ rating: "lukewarm", outcome: "odd_outcome" })]);
    render(<DebriefPanel eventId="e1" />);
    fireEvent.change(screen.getByLabelText("Next step for Cy Foe"), { target: { value: "Call back" } });
    fireEvent.blur(screen.getByLabelText("Next step for Cy Foe"));
    expect(api.edit).toHaveBeenCalledTimes(1);
    expect(api.edit.mock.calls[0][0]).toEqual({ leadId: "l1", edit: { next_step: "Call back" } });
  });

  it("shows every stored value with its label", () => {
    for (const [rating, label] of [["hot", "Hot"], ["warm", "Warm"], ["cold", "Cold"]]) {
      api.debrief = debriefOf([lead({ rating })]);
      const { unmount } = render(<DebriefPanel eventId="e1" />);
      expect((screen.getByLabelText("Rating for Cy Foe") as HTMLSelectElement).selectedOptions[0].textContent).toBe(label);
      unmount();
    }
    for (const [outcome, label] of [[null, "Open"], ["demo_scheduled", "Demo scheduled"], ["cold", "Cold"], ["no_show", "No-show"]]) {
      api.debrief = debriefOf([lead({ outcome })]);
      const { unmount } = render(<DebriefPanel eventId="e1" />);
      expect((screen.getByLabelText("Outcome for Cy Foe") as HTMLSelectElement).selectedOptions[0].textContent).toBe(label);
      unmount();
    }
  });

  it("shows a missing rating as Not rated and an unknown lead status as text", () => {
    api.debrief = debriefOf([lead({ rating: null, status: "weird_status_x" })]);
    render(<DebriefPanel eventId="e1" />);
    expect((screen.getByLabelText("Rating for Cy Foe") as HTMLSelectElement).selectedOptions[0].textContent).toBe("Not rated");
    expect(screen.getByText("Weird status x")).toBeInTheDocument();
  });

  it("shows an error state with a retry, not the empty state, when the debrief fails", () => {
    api.debrief = failed();
    render(<DebriefPanel eventId="e1" />);
    expect(screen.getByText("Couldn't load the debrief. Try again.")).toBeInTheDocument();
    expect(screen.queryByText("No leads from this event yet")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect((api.debrief.refetch as ReturnType<typeof vi.fn>)).toHaveBeenCalled();
  });

  it("still shows the real empty state when there are no leads", () => {
    api.debrief = debriefOf([]);
    render(<DebriefPanel eventId="e1" />);
    expect(screen.getByText("No leads from this event yet")).toBeInTheDocument();
  });
});

describe("Guests", () => {
  it("shows an error state, not 'No expected guests yet', when the request fails", () => {
    api.guests = failed();
    render(<GuestsPanel eventId="e1" />);
    expect(screen.getByText("Couldn't load the expected guests. Try again.")).toBeInTheDocument();
    expect(screen.queryByText("No expected guests yet")).toBeNull();
  });

  it("shows a toast when Arrived fails to save", () => {
    api.guests = ok([{ id: "g1", person: "Pat", gift_given: false, attended: false }]);
    api.editGuest.mockImplementation((_vars, options) => options.onError(new Error("boom")));
    render(<GuestsPanel eventId="e1" />);
    fireEvent.click(screen.getByRole("button", { name: "Arrived" }));
    expect(api.toastError).toHaveBeenCalledWith("That didn't save. Try again.");
  });

  it("disables the buttons of the guest being saved", () => {
    api.guests = ok([{ id: "g1", person: "Pat", gift: "Mug", gift_given: false, attended: false }]);
    api.guestPending = { isPending: true, variables: { id: "g1" } };
    render(<GuestsPanel eventId="e1" />);
    expect(screen.getByRole("button", { name: "Arrived" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Gave the gift" })).toBeDisabled();
  });
});

describe("During page", () => {
  it("shows an error state, not 'There are no events yet', when events fail to load", () => {
    api.choices = failed();
    render(<MemoryRouter><DuringPage /></MemoryRouter>);
    expect(screen.getByText("Couldn't load the events. Try again.")).toBeInTheDocument();
    expect(screen.queryByText("There are no events yet.")).toBeNull();
  });

  it("shows a visible 'No events yet' option when there truly are none", () => {
    api.choices = ok({ today: [], all: [] });
    render(<MemoryRouter><DuringPage /></MemoryRouter>);
    expect((screen.getByLabelText("Event") as HTMLSelectElement).selectedOptions[0].textContent).toBe("No events yet");
    expect(screen.getByText("There are no events yet.")).toBeInTheDocument();
  });
});
