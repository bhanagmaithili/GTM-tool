import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { JobView, MigrationOverview } from "@/shared/api/generated/model";
import { MigrationExisting } from "./MigrationExisting";

const api = vi.hoisted(() => ({ importFolder: vi.fn(), readFolder: vi.fn() }));

vi.mock("@/shared/api/generated/migration/migration", () => ({ importExistingDataFolder: api.importFolder, readExistingDataFolder: api.readFolder }));

const tab = (name: string, role: string, fields: Record<string, unknown> = {}) => ({ name, role, rows: 3, columns: [{ header: "Accounts", field: "company", example: "Zuora" }], ...fields });
const view = (files: unknown[]) =>
  ({ jobs: [{ key: "M2b", status: "dry_run_done", phase: "check", report: { files, file_count: 1, tab_count: 3, row_count: 9 } } as unknown as JobView], reps: [{ id: "r1", name: "Pravalika Jamalpur", role: "ae" }], existing_fields: ["company"], existing_folder_link: "x" }) as unknown as MigrationOverview;

describe("MigrationExisting", () => {
  beforeEach(() => {
    api.importFolder.mockReset();
    api.importFolder.mockResolvedValue({});
  });

  it("starts with what it thinks has nothing to take unticked, sends each tab's job, and a tick overrules a skip", async () => {
    const onAct = vi.fn((work: () => Promise<MigrationOverview>) => void work());
    render(<MigrationExisting view={view([{ id: "f1", name: "AMJ - Pravs", rep_id: "r1", error: null, tabs: [tab("Accounts", "accounts"), tab("Contacts ", "import"), tab("Prospects research ", "skip")] }])} confirmed busy={false} onAct={onAct} />);
    const research = screen.getByRole("checkbox", { name: /Prospects research/ }) as HTMLInputElement;
    expect(research.checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: /^Accounts/ }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("combobox", { name: "What to do with Accounts" }) as HTMLSelectElement).value).toBe("accounts");
    expect(screen.getAllByRole("option", { name: "Accounts only, no contacts" }).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Import what's ticked" }));
    await waitFor(() => expect(api.importFolder).toHaveBeenCalledTimes(1));
    const sent = api.importFolder.mock.calls[0][0].files.f1;
    expect(sent.rep_id).toBe("r1");
    expect(Object.keys(sent.tabs).sort()).toEqual(["Accounts", "Contacts "]);
    expect(sent.roles).toEqual({ Accounts: "accounts", "Contacts ": "import" });

    fireEvent.click(research);
    expect((screen.getByRole("combobox", { name: /What to do with Prospects research/ }) as HTMLSelectElement).value).toBe("import");
  });
});
