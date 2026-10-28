import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FieldRead } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { toast, TooltipProvider } from "@/shared/ui";
import { FieldEditor } from "./FieldEditor";

const saveField = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/generated/settings/settings", () => ({
  getListSettingFieldsQueryKey: () => ["/api/v2/settings/fields"],
  useSaveSettingField: () => ({ mutateAsync: saveField, isPending: false }),
  useResetSettingField: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const FIELD: FieldRead = {
  entity: "deal", field: "marketing_source", title: "Marketing channels", description: "", fixed: false, template: null, values_from_label: false,
  section: "fields", items: "Options", locked: ["other"], anyone_edits: true, groups: [], defaults: [], customized: true, updated_at: null,
  updated_by: null, version: "v1",
  options: [
    { value: "linkedin_ads", label: "LinkedIn Ads", color: "gray", hint: null, flags: {}, items: ["Q4"] },
    { value: "other", label: "Other", color: "gray", hint: null, flags: { needs_detail: true }, items: null },
  ],
};

function show(field: FieldRead) {
  const client = new QueryClient();
  const tree = (current: FieldRead) => (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <FieldEditor field={current} canEdit />
      </TooltipProvider>
    </QueryClientProvider>
  );
  const view = render(tree(field));
  return (next: FieldRead) => view.rerender(tree(next));
}

async function renameFirst(to: string) {
  const name = screen.getAllByLabelText("Name")[0];
  await userEvent.clear(name);
  await userEvent.type(name, to);
}

describe("FieldEditor", () => {
  beforeEach(() => vi.clearAllMocks());

  it("saves against the version the edit started from, even after the list refreshes", async () => {
    const refresh = show(FIELD);
    await renameFirst("LinkedIn");
    // Someone else's save arrives while this edit is open: the edit keeps the version it started from.
    refresh({ ...FIELD, version: "v2", options: [{ ...FIELD.options[0], items: ["Q4", "Q1"] }, FIELD.options[1]] });
    saveField.mockResolvedValue({ ...FIELD, version: "v3" });

    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(saveField).toHaveBeenCalledWith(expect.objectContaining({ data: expect.objectContaining({ version: "v1" }) }));
  });

  it("starts from the latest version when the edit begins after a refresh", async () => {
    const refresh = show(FIELD);
    refresh({ ...FIELD, version: "v2" });
    saveField.mockResolvedValue({ ...FIELD, version: "v3" });

    await renameFirst("LinkedIn");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(saveField).toHaveBeenCalledWith(expect.objectContaining({ data: expect.objectContaining({ version: "v2" }) }));
  });

  it("says so when someone changed the options since it was opened", async () => {
    show(FIELD);
    saveField.mockRejectedValue(new ApiError(409, "Conflict", "Marketing channels changed since you opened them. Discard your changes to see the latest, then make yours again."));

    await renameFirst("LinkedIn");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("changed since you opened them"), expect.objectContaining({ action: expect.anything() }));
    expect(toast.success).not.toHaveBeenCalled();
  });
});
