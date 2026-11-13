import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { WorkZone } from "./WorkZone";

const mutate = vi.fn();
const state = { work_timezone: null as string | null };

vi.mock("@/shared/api/generated/me/me", () => ({
  getGetWorkTimezoneQueryKey: () => ["work-timezone"],
  useGetWorkTimezone: () => ({
    data: {
      work_timezone: state.work_timezone,
      workspace_timezone: "UTC",
      friendly: [
        { name: "America/Los_Angeles", label: "PST (Pacific)" },
        { name: "Asia/Kolkata", label: "IST (India)" },
      ],
      others: ["Europe/Paris"],
    },
  }),
  useSetWorkTimezone: () => ({ mutate, isError: false }),
}));

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <WorkZone />
    </QueryClientProvider>,
  );
}

describe("WorkZone", () => {
  beforeEach(() => {
    mutate.mockClear();
    state.work_timezone = null;
  });

  it("shows the workspace default until a zone is chosen", () => {
    show();
    expect(screen.getByLabelText("Work time zone")).toHaveDisplayValue("Workspace default (UTC)");
  });

  it("shows the saved zone by its friendly label", () => {
    state.work_timezone = "Asia/Kolkata";
    show();
    expect(screen.getByLabelText("Work time zone")).toHaveDisplayValue("IST (India)");
  });

  it("saves the IANA name of a friendly choice, and any other listed zone", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText("Work time zone"), "America/Los_Angeles");
    expect(mutate).toHaveBeenLastCalledWith({ data: { work_timezone: "America/Los_Angeles" } });
    await userEvent.selectOptions(screen.getByLabelText("Work time zone"), "Europe/Paris");
    expect(mutate).toHaveBeenLastCalledWith({ data: { work_timezone: "Europe/Paris" } });
  });

  it("clears the setting when the default is chosen again", async () => {
    state.work_timezone = "Asia/Kolkata";
    show();
    await userEvent.selectOptions(screen.getByLabelText("Work time zone"), "");
    expect(mutate).toHaveBeenLastCalledWith({ data: { work_timezone: null } });
  });
});
