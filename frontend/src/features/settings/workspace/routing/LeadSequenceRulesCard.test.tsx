import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LeadSequenceRulesCard } from "./LeadSequenceRulesCard";

const api = vi.hoisted(() => ({ rules: [] as unknown[], save: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({
  getGetSequenceRulesQueryKey: () => ["rules"],
  useGetSequenceRules: () => ({ data: { rules: api.rules } }),
  saveSequenceRules: api.save,
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useListSequences: () => ({
    data: [
      { id: "s-demo", name: "Demo inbound", reviewed: true, audience: "inbound", status: "active", status_label: "Published" },
      { id: "s-draft", name: "Ebook nurture", reviewed: true, audience: "inbound", status: "draft", status_label: "Draft" },
      { id: "s-outbound", name: "Cold outreach", reviewed: true, audience: "outbound", status: "active", status_label: "Published" },
      { id: "s-auto", name: "Auto sender", reviewed: false, audience: "inbound", status: "active", status_label: "Published" },
    ],
  }),
}));

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LeadSequenceRulesCard />
    </QueryClientProvider>,
  );
}

describe("LeadSequenceRulesCard", () => {
  beforeEach(() => {
    api.save.mockReset();
    api.save.mockImplementation(async (body: unknown) => body);
    api.rules = [];
  });

  it("lists the four lead types with no sequence yet, offers only Review and send sequences, and holds partnerships", () => {
    show();
    for (const label of ["Demo request", "Contact sales", "Content download", "Event"]) expect(screen.getByLabelText(`${label} sequence`)).toBeVisible();
    const options = Array.from((screen.getByLabelText("Demo request sequence") as HTMLSelectElement).options).map((o) => o.textContent);
    expect(options).toEqual(["No sequence", "Demo inbound"]);
    expect(screen.getByText(/not enrolled in a sequence until Rakesh decides/)).toBeVisible();
  });

  it("saves a per-type rule and keeps a narrower rule untouched and first", async () => {
    api.rules = [
      { id: "r1", name: "Summit", active: true, lead_type: "event", form_contains: "summit", sequence_id: "s-auto" },
      { id: "r2", name: "Demo", active: true, lead_type: "demo_request", sequence_id: "s-demo" },
    ];
    show();
    expect(screen.getByText(/1 other rule/)).toBeVisible();
    expect((screen.getByLabelText("Demo request sequence") as HTMLSelectElement).value).toBe("s-demo");
    await userEvent.selectOptions(screen.getByLabelText("Content download sequence"), "s-demo");
    await userEvent.click(screen.getByRole("button", { name: "Save sequences" }));
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const sent = api.save.mock.calls[0][0].rules;
    expect(sent[0]).toEqual({ id: "r1", name: "Summit", active: true, lead_type: "event", form_contains: "summit", sequence_id: "s-auto" });
    expect(sent.slice(1).map((r: { lead_type: string; sequence_id: string; active: boolean }) => [r.lead_type, r.sequence_id, r.active])).toEqual([
      ["demo_request", "s-demo", true],
      ["ad_content", "s-demo", true],
    ]);
  });

  it("clearing a type removes its rule", async () => {
    api.rules = [{ id: "r2", name: "Demo", active: true, lead_type: "demo_request", sequence_id: "s-demo" }];
    show();
    await userEvent.selectOptions(screen.getByLabelText("Demo request sequence"), "");
    await userEvent.click(screen.getByRole("button", { name: "Save sequences" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ rules: [] }));
  });
});
