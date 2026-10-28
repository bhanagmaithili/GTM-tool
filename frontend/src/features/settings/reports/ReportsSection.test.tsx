import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ReportsSection } from "./ReportsSection";

vi.mock("@/shared/api/legacySettings", () => ({
  analyticsSettings: async () => ({ stage_change_alert_emails: ["john@beacon.li"] }),
  setAnalyticsSettings: vi.fn(),
}));
vi.mock("./RebuiltReportsCard", () => ({ RebuiltReportsCard: () => null }));
vi.mock("./RunReportCard", () => ({ RunReportCard: () => null }));
vi.mock("./PodReportCard", () => ({ PodReportCard: () => null }));
vi.mock("./WeeklyReportCard", () => ({ WeeklyReportCard: () => null }));

const me = (capabilities: string[]): MeRead => ({ id: "u1", email: "john@beacon.li", name: "John", role: "ae", is_admin: false, impersonated_by: null, capabilities, flags: [] });

function show(viewer: MeRead, canEdit: boolean) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ReportsSection me={viewer} canEdit={canEdit} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Settings → Reports", () => {
  it("lets whoever manages the reports keep the stage-change alert list, as the server does", async () => {
    show(me(["manage_reports"]), true);
    expect(await screen.findByLabelText("Who gets stage alerts")).toBeEnabled();
  });

  it("keeps it read-only for everyone else", async () => {
    show(me([]), false);
    expect(await screen.findByLabelText("Who gets stage alerts")).toBeDisabled();
  });
});
