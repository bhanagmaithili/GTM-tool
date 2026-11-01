import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MigrationOverview, ProspectingEstimate, StartButton } from "@/shared/api/generated/model";
import { MigrationStarts } from "./MigrationStarts";

const api = vi.hoisted(() => ({ estimate: vi.fn(), release: vi.fn(), start: vi.fn() }));

vi.mock("@/shared/api/generated/migration/migration", () => ({
  useGetMigrationEstimate: (params: { hold: string[] }) => ({ data: api.estimate(params) }),
  releaseHeldAccounts: api.release,
  startMigrationRun: api.start,
}));

const emptyEstimate = (fields: Partial<ProspectingEstimate> = {}): ProspectingEstimate => ({ part_1: { accounts: 0 }, held: { accounts: 0 }, older_review: { accounts: 0 }, left_out: {}, moltsets_tokens_left: null, tokens_warning: null, export_31_oct: {}, ...fields });
const start = (key: string, label: string, jobKey: string, fields: Partial<StartButton> = {}): StartButton => ({ key, label, job: jobKey, started_at: null, can_click: false, why_not: null, ...fields });
const overview = (fields: Partial<MigrationOverview> = {}) => ({ estimate: emptyEstimate(), starts: [], hold_choices: [], held_users: [], release_held: null, held_accounts: [], ...fields }) as unknown as MigrationOverview;
const page = (view: MigrationOverview) => render(<MigrationStarts view={view} busy={false} onAct={(work) => work().then(() => undefined)} />);

describe("MigrationStarts", () => {
  beforeEach(() => {
    for (const mock of Object.values(api)) mock.mockReset();
  });

  it("holds who's ticked when prospecting starts, with the estimate following the choice", async () => {
    const before = emptyEstimate({ part_1: { accounts: 10 }, held: { accounts: 0 } });
    api.estimate.mockImplementation(({ hold }: { hold: string[] }) => (hold.length ? emptyEstimate({ part_1: { accounts: 6 }, held: { accounts: 4 } }) : before));
    api.start.mockResolvedValue({});
    page(overview({
      starts: [start("prospecting", "Start prospecting (M7)", "M7", { can_click: true })],
      estimate: before,
      hold_choices: [{ id: "u1", name: "Bhavya Mukkera" }, { id: "u2", name: "Sam" }],
    })); // prettier-ignore
    fireEvent.click(screen.getByRole("button", { name: "Start prospecting (M7)" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByRole("group", { name: "Hold accounts owned by" })).toBeTruthy();
    fireEvent.click(dialog.getByRole("checkbox", { name: "Bhavya Mukkera" }));
    expect(api.estimate).toHaveBeenLastCalledWith({ hold: ["u1"] });
    const numbers = within(dialog.getByRole("table", { name: "Part 1, the held accounts and the older accounts, side by side" }));
    expect(within(numbers.getByRole("row", { name: /^Accounts/ })).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["6", "4", "0"]);
    fireEvent.click(dialog.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(api.start).toHaveBeenCalledWith("prospecting", { held_user_ids: ["u1"] }));
  });

  it("only shows Release held accounts while something's held, and asks with the held numbers first", async () => {
    api.release.mockResolvedValue({});
    const held = emptyEstimate({ part_1: { accounts: 10 }, held: { accounts: 133 } });
    page(overview({ estimate: held, held_users: [{ id: "u1", name: "Bhavya Mukkera" }], starts: [start("prospecting", "Start prospecting (M7)", "M7", { started_at: "2026-10-31T10:00:00Z" })], release_held: start("release", "Release held accounts", "M7", { can_click: true }), held_accounts: [{ company_id: "c1", company: "Acme", owner: "Bhavya Mukkera", mode: "new", status: "held - waiting for rep data" }] }));
    expect(screen.getByText("Held: Bhavya Mukkera")).toBeTruthy();
    expect(screen.getByText("133 accounts are held - waiting for rep data.")).toBeTruthy();
    expect(screen.getByText("Acme (Bhavya Mukkera, new): held - waiting for rep data")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Release held accounts" }));
    const dialog = within(screen.getByRole("dialog"));
    const numbers = within(dialog.getByRole("table", { name: "The held accounts" }));
    expect(numbers.getByRole("columnheader", { name: "Held (Part 2)" })).toBeTruthy();
    expect(numbers.queryByRole("columnheader", { name: "Part 1" })).toBeNull();
    expect(api.release).not.toHaveBeenCalled();
    fireEvent.click(dialog.getByRole("button", { name: "Release and run" }));
    await waitFor(() => expect(api.release).toHaveBeenCalled());
  });

  it("has no Release button with nothing held", () => {
    page(overview());
    expect(screen.queryByRole("button", { name: "Release held accounts" })).toBeNull();
  });
});
