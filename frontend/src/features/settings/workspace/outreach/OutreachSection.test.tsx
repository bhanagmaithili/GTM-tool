import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead, OutreachSettingsView } from "@/shared/api/generated/model";
import { OutreachSection } from "./OutreachSection";

const api = vi.hoisted(() => ({ data: null as unknown, save: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetOutreachSettings: () => ({ data: api.data, isLoading: false, error: null }),
  getGetOutreachSettingsQueryKey: () => ["outreach"],
  saveOutreachSettings: api.save,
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
    fireEvent.click(screen.getAllByRole("button", { name: /Save/ })[0]);
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const sent = api.save.mock.calls[0][0];
    expect(sent.ps_line).toBe("P.S. reply no");
    expect(sent.domains).toEqual(["one.co", "two.co"]);
    expect(sent).not.toHaveProperty("templates");
    expect(sent).not.toHaveProperty("can_edit");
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

  it("reads only for someone who can't change it", () => {
    api.data = view({ can_edit: false });
    render(<OutreachSection canEdit={false} me={{} as MeRead} />);
    expect((screen.getByLabelText("P.S. line") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByLabelText("Default template") as HTMLSelectElement).disabled).toBe(true);
  });
});
