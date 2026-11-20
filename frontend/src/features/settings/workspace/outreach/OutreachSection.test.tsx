import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, OutreachSettingsView } from "@/shared/api/generated/model";
import { OutreachSection } from "./OutreachSection";

const api = vi.hoisted(() => ({ data: null as unknown, save: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
// The demo rule card (20 Nov 2026) is for admins only and has its own test: this section is read here as someone who isn't one.
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "ae", is_admin: false } }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetOutreachSettings: () => ({ data: api.data, isLoading: false, error: null }),
  getGetOutreachSettingsQueryKey: () => ["outreach"],
  saveOutreachSettings: api.save,
  useGetWritingRules: () => ({ data: undefined, isLoading: true, error: null }),
  getGetWritingRulesQueryKey: () => ["writing"],
  saveWritingRules: vi.fn(),
  useGetReplyToneRead: () => ({ data: undefined, isLoading: true, error: null }),
  getGetReplyToneReadQueryKey: () => ["tone"],
  useGetEmailDomainCheck: () => ({ data: undefined, isLoading: true, error: null }),
  getGetEmailDomainCheckQueryKey: () => ["domain-check"],
  switchEmailDomainCheck: vi.fn(),
  switchReplyToneRead: vi.fn(),
  previewReplyToneBackfill: vi.fn(),
  runReplyToneBackfill: vi.fn(),
}));

const view = (fields: Partial<OutreachSettingsView> = {}): OutreachSettingsView => ({
  can_edit: true, domains: ["trybeacon.co"], default_sequence_id: "s1", ps_line: "P.S. no thanks", window_start: "08:00", window_end: "17:30", inbox_cap: 30, ramp_week_1: 15, ramp_week_2: 25, bounce_pause_rate: 0.02, new_per_day: null, late_stages: ["poc_wip"],
  templates: [{ id: "s1", name: "Beacon 19-day" }, { id: "s2", name: "Other" }], stages: [{ id: "poc_wip", label: "POC WIP" }], ...fields,
}); // prettier-ignore

describe("Settings: Outreach", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.save.mockResolvedValue(view());
    api.data = view();
  });

  it("saves what changed, without what's only shown", async () => {
    render(<OutreachSection canEdit me={{} as MeRead} />);
    fireEvent.change(screen.getByLabelText("P.S. line"), { target: { value: "P.S. reply no" } });
    fireEvent.change(screen.getByLabelText("Outreach domains"), { target: { value: "one.co, two.co" } });
    // Each card saves its own edits, and only those: no cap, ramp or shown-only field goes with them.
    const saves = screen.getAllByRole("button", { name: /Save/ });
    expect(saves).toHaveLength(2);
    fireEvent.click(saves[0]);
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ ps_line: "P.S. reply no" }));
    fireEvent.click(saves[1]);
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ domains: ["one.co", "two.co"] }));
  });

  it("marks and saves only the card that was edited (Verify, 5 Nov: editing domains marked the Sending card too)", async () => {
    render(<OutreachSection canEdit me={{} as MeRead} />);
    fireEvent.change(screen.getByLabelText("Outreach domains"), { target: { value: "trybeacon.co, beaconli.mx" } });
    fireEvent.blur(screen.getByLabelText("Emails a day, per inbox"));
    expect(screen.getAllByText("Unsaved changes")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ domains: ["trybeacon.co", "beaconli.mx"] }));
  });

  it("is clean on load, and clicking through a box without changing it leaves it clean, even with a stored value out of range", () => {
    api.data = view({ inbox_cap: 250, ramp_week_2: 25 });
    render(<OutreachSection canEdit me={{} as MeRead} />);
    expect(screen.queryByText("Unsaved changes")).toBeNull();
    const cap = screen.getByLabelText("Emails a day, per inbox");
    fireEvent.focus(cap);
    fireEvent.blur(cap);
    fireEvent.blur(screen.getByLabelText("Pause an inbox at"));
    expect(screen.queryByText("Unsaved changes")).toBeNull();
  });

  it("shows the bounce line as a percent and saves it as a rate", async () => {
    render(<OutreachSection canEdit me={{} as MeRead} />);
    const field = screen.getByLabelText("Pause an inbox at") as HTMLInputElement;
    expect(field.value).toBe("2");
    fireEvent.change(field, { target: { value: "3" } });
    fireEvent.blur(field);
    fireEvent.click(screen.getAllByRole("button", { name: /Save/ })[0]);
    await waitFor(() => expect(api.save.mock.calls[0][0].bounce_pause_rate).toBeCloseTo(0.03));
  });

  it("has the sends an inbox needs before bounces can pause it, starting at 50, and says it beside the rate", async () => {
    render(<OutreachSection canEdit me={{} as MeRead} />);
    const field = screen.getByLabelText("Sends before an inbox can pause") as HTMLInputElement;
    expect(field.value).toBe("50");
    expect(screen.getByText("Bounces over 7 days, with at least 50 sends.")).toBeTruthy();
    fireEvent.change(field, { target: { value: "80" } });
    fireEvent.blur(field);
    expect(screen.getByText("Bounces over 7 days, with at least 80 sends.")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /Save/ })[0]);
    await waitFor(() => expect(api.save.mock.calls[0][0]).toEqual({ bounce_min_sends: 80 }));
  });

  it("reads only for someone who can't change it", () => {
    api.data = view({ can_edit: false });
    render(<OutreachSection canEdit={false} me={{} as MeRead} />);
    expect((screen.getByLabelText("P.S. line") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByLabelText("Default template") as HTMLSelectElement).disabled).toBe(true);
  });
});
