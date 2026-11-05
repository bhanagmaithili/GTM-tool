import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { TeamSection } from "./TeamSection";

const teammate = { id: "u2", email: "sam@beacon.li", name: "Sam Rep", avatar_url: null, role: "sdr", is_active: true, takes_new_accounts: true, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" };
// Staging has members with no role at all; the page must still draw.
const roleless = { ...teammate, id: "u3", email: "old@beacon.li", name: "Old Account", role: "" };
vi.mock("@/shared/api/legacyTeam", () => ({
  listUsers: async () => [teammate, roleless],
  listActiveUsers: async () => [teammate],
  analyticsRoster: async () => ({ user_ids: [], default_emails: [] }),
  setAnalyticsRoster: vi.fn(),
  updateUser: vi.fn(),
  deleteUser: vi.fn(),
}));
vi.mock("@/shared/api/legacyDashboard", () => ({ listPods: async () => [] }));
vi.mock("@/shared/api/generated/team/team", () => ({
  useGetTeamPresence: () => ({ data: [{ user_id: "u2", state: "idle", last_seen_at: new Date().toISOString(), last_active_at: new Date(Date.now() - 20 * 60_000).toISOString() }] }),
}));
vi.mock("@/features/settings/mailboxes/TeamMailboxesCard", () => ({ TeamMailboxesCard: () => <p>Team mailboxes card</p> }));
vi.mock("@/features/settings/mailboxes/NeverLogCard", () => ({
  NeverLogCard: ({ canEdit }: { canEdit: boolean }) => <p>{canEdit ? "Never-log list, editable" : "Never-log list, read-only"}</p>,
}));

const me = (capabilities: string[], impersonated_by: string | null = null): MeRead => ({
  id: "u1", email: "john@beacon.li", name: "John Sales", role: "ae", is_admin: false, impersonated_by, view_only: Boolean(impersonated_by), capabilities, flags: [],
});

function show(viewer: MeRead, canEdit: boolean) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <TeamSection me={viewer} canEdit={canEdit} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TeamSection", () => {
  it("shows the team's mailboxes to whoever may see them, as the server decides, even without Manage teammates", async () => {
    show(me(["view_team_mailboxes"]), false);

    expect(await screen.findByText("Team mailboxes card")).toBeInTheDocument();
    // The never-log list for everyone is theirs to keep too; the card asks the server whether they may.
    expect(screen.getByText("Never-log list, editable")).toBeInTheDocument();
  });

  it("leaves the mailboxes out for someone who manages teammates but may not see mailboxes, and changes nothing while viewing as someone", async () => {
    show(me(["manage_users"]), true);
    expect(await screen.findByText("Sam Rep")).toBeInTheDocument();
    expect(screen.queryByText("Team mailboxes card")).not.toBeInTheDocument();

    show(me(["view_team_mailboxes"], "admin-1"), false);
    expect(await screen.findByText("Never-log list, read-only")).toBeInTheDocument();
  });

  it("draws a member with no role, and shows who is idle to someone who manages the team", async () => {
    show(me(["manage_users"]), true);
    expect(await screen.findByText("Old Account")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "No role" })).toBeInTheDocument();
    expect(screen.getByText(/Idle, last did something 20 minutes ago/)).toBeInTheDocument();
    expect(screen.getByText("Right now")).toBeInTheDocument();
  });
});
