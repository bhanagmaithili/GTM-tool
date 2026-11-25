import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import type { PodSchedule } from "@/shared/api/legacyReports";
import { TooltipProvider } from "@/shared/ui";
import { PodReportCard } from "./PodReportCard";

const api = vi.hoisted(() => ({ get: vi.fn(), set: vi.fn() }));
vi.mock("@/shared/api/legacyReports", () => ({ reportSchedule: api.get, setReportSchedule: api.set, sendPodReport: vi.fn() }));

const SCHEDULE: PodSchedule = {
  enabled: true, recipients: ["jacob@beacon.li"], send_timezone: "Asia/Kolkata", send_hour: 7, send_minute: 30, send_days: ["mon"], nonprod_scheduled_enabled: false, nonprod_recipients: [],
  cutoff_timezone: "Asia/Kolkata", cutoff_hour: 7, cutoff_minute: 0, report_label_timezone: "America/Chicago", weekly_report_day: "fri", skip_weekends: true, include_india: false,
} as unknown as PodSchedule;
const me = { id: "u1", email: "m@beacon.li", name: "M", role: "admin", is_admin: true, impersonated_by: null, capabilities: [], flags: [] } as MeRead;

const show = (pod: "us" | "india") =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PodReportCard pod={pod} canEdit me={me} />
      </TooltipProvider>
    </QueryClientProvider>,
  );

describe("One email for both pods", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockResolvedValue(SCHEDULE);
    api.set.mockImplementation(async (_pod: string, changes: object) => ({ ...SCHEDULE, ...changes }));
  });

  it("is a switch on the US pod's card, off to start with, and saves only that change", async () => {
    show("us");
    const toggle = await screen.findByRole("switch", { name: "Include the India pod in this email" });
    expect(toggle).not.toBeChecked();
    expect(screen.getByText(/India pod's own email is paused while this is on/)).toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    await waitFor(() => expect(api.set).toHaveBeenCalledWith("us", { include_india: true }));
  });

  it("is not on the India pod's card", async () => {
    show("india");
    await screen.findByText(/India pod call report/);
    expect(screen.queryByRole("switch", { name: "Include the India pod in this email" })).toBeNull();
  });
});
