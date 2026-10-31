import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { JobView, MigrationOverview } from "@/shared/api/generated/model";
import { MigrationExisting } from "./MigrationExisting";

const api = vi.hoisted(() => ({ importFolder: vi.fn(), readFolder: vi.fn() }));

vi.mock("@/shared/api/generated/migration/migration", () => ({ importExistingDataFolder: api.importFolder, readExistingDataFolder: api.readFolder }));

const tab = (name: string, role: string, fields: Record<string, unknown> = {}) => ({ name, role, rows: 3, columns: [{ header: "Accounts", field: "company", example: "Zuora" }], ...fields });
const view = (files: unknown[], listing = "first") =>
  ({ jobs: [{ key: "M2b", status: "dry_run_done", phase: "check", report: { listing, files, file_count: 1, tab_count: 3, row_count: 9 } } as unknown as JobView], reps: [{ id: "r1", name: "Pravalika Jamalpur", role: "ae" }], existing_fields: ["company"], existing_folder_link: "x" }) as unknown as MigrationOverview;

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

  it("forgets its choices when the folder's been read again, with the same files, and imports from that reading", async () => {
    const onAct = vi.fn((work: () => Promise<MigrationOverview>) => void work());
    const file = (fields: Record<string, unknown>, tabs: unknown[]) => ({ id: "f1", name: "AMJ - Pravs", error: null, tabs, ...fields });
    const page = (current: MigrationOverview) => <MigrationExisting view={current} confirmed busy={false} onAct={onAct} />;
    const { rerender } = render(page(view([file({ rep_id: null }, [tab("Accounts", "import", { columns: [{ header: "Accounts", field: null, example: "Zuora" }] }), tab("Research", "import")])], "old")));
    expect((screen.getByRole("checkbox", { name: /Research/ }) as HTMLInputElement).checked).toBe(true);

    rerender(page(view([file({ rep_id: "r1" }, [tab("Accounts", "accounts"), tab("Research", "skip")])], "new")));
    expect((screen.getByRole("checkbox", { name: /Research/ }) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Import what's ticked" }));
    await waitFor(() => expect(api.importFolder).toHaveBeenCalledTimes(1));
    const sent = api.importFolder.mock.calls[0][0];
    expect(sent.listing).toBe("new");
    expect(sent.files.f1).toMatchObject({ rep_id: "r1", roles: { Accounts: "accounts" }, tabs: { Accounts: { Accounts: "company" } } });
    expect(Object.keys(sent.files.f1.tabs)).toEqual(["Accounts"]);
  });
});
