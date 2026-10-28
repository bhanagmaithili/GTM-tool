import { render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { AccountRecordPage } from "./AccountRecordPage";

const teamQueries = vi.fn();
let me: Partial<MeRead> = {};

vi.mock("@/shared/api/generated/accounts/accounts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/accounts/accounts")>()),
  useGetAccount: () => ({ isLoading: true }),
  useGetAccountOptions: () => ({ data: undefined }),
}));
vi.mock("@/shared/api/generated/team/team", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/team/team")>()),
  useListTeamMembers: (options: unknown) => {
    teamQueries(options);
    return { data: undefined };
  },
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me }) }));

function openAccount() {
  render(
    <MemoryRouter initialEntries={["/accounts/a1"]}>
      <Routes>
        <Route path="/accounts/:id" element={<AccountRecordPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AccountRecordPage", () => {
  it("loads the team for reps too: the Tasks tab picks and shows assignees from it", () => {
    me = { id: "u1", name: "Sam Sdr", role: "sdr", is_admin: false, capabilities: [], flags: [] };
    openAccount();

    expect(teamQueries).toHaveBeenCalled();
    for (const [options] of teamQueries.mock.calls) expect((options as { query?: { enabled?: boolean } }).query?.enabled).not.toBe(false);
  });
});
