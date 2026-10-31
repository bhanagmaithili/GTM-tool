import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { SettingsTab } from "./SettingsTab";

const api = vi.hoisted(() => ({ outreachEnabled: false }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  getGetSequenceDetailQueryKey: () => ["detail"],
  getListSequencesQueryKey: () => ["list"],
  useGetSendingSettings: () => ({ data: { settings: { window_start: "09:00", window_end: "17:00", days: [0, 1, 2, 3, 4, 5], reply_scope: "person" } } }),
  useUpdateSequence: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetOutreachSettings: ({ query }: { query: { enabled: boolean } }) => {
    api.outreachEnabled = query.enabled;
    return { data: query.enabled ? { window_start: "08:00", window_end: "17:30" } : undefined };
  },
}));

const detail = (fields: Partial<SequenceDetail>): SequenceDetail => ({ id: "s1", name: "Campaign", description: null, shared: true, can_edit: true, settings: {}, versions: [], owner: null, ...fields }) as SequenceDetail;

describe("A sequence's own settings", () => {
  beforeEach(() => {
    api.outreachEnabled = false;
  });

  it("a reviewed campaign falls back on Outreach's hours and can have its own prompt", () => {
    render(<SettingsTab detail={detail({ reviewed: true })} />);
    expect(screen.getByText(/Off: Settings → Outreach's Mon–Fri, 08:00–17:30/)).toBeTruthy();
    expect(screen.getByLabelText("This campaign's own prompt")).toBeTruthy();
  });

  it("an older sequence keeps the workspace's hours and has no prompt", () => {
    render(<SettingsTab detail={detail({ reviewed: false })} />);
    expect(api.outreachEnabled).toBe(false);
    expect(screen.getByText(/Off: the workspace's .*09:00–17:00/)).toBeTruthy();
    expect(screen.queryByLabelText("This campaign's own prompt")).toBeNull();
  });
});
