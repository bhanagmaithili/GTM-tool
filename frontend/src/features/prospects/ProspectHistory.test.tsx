import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ProspectHistoryEntry } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { ProspectHistory } from "./ProspectHistory";

const entries: ProspectHistoryEntry[] = [
  {
    occurred_at: "2026-10-27T10:00:00Z",
    actor: { id: "u1", name: "Ada Admin" },
    kind: "changed",
    changes: { sdr_id: { from: "Sam Sdr", to: "Rae Rep" } },
    via: "bulk",
  },
  { occurred_at: "2026-10-20T09:00:00Z", actor: { id: "u1", name: "Ada Admin" }, kind: "note", note: "Met at the Austin event", via: "app" },
  {
    occurred_at: "2025-04-01T09:00:00Z",
    actor: null,
    actor_name: "Sipra Palta",
    kind: "created",
    via: "backfill",
    note: 'Going by who uploaded the batch file "accounts_sg.csv" this account came in with.',
  },
];

vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspectHistory: (id: string) => ({
    isLoading: false,
    error: null,
    data:
      id === "unknown"
        ? [{ occurred_at: "2025-03-01T09:00:00Z", actor: null, kind: "created", via: "backfill" }]
        : id === "call"
          ? [{ occurred_at: "2026-10-28T23:18:40Z", actor: { id: "u2", name: "Rae Rep" }, kind: "changed", changes: { next_followup_at: { from: null, to: "2026-10-29T17:00:00" } } }]
          : entries,
  }),
}));

describe("ProspectHistory", () => {
  it("shows both logs' entries with who did it and how", () => {
    render(<ProspectHistory prospectId="p1" options={undefined} />);

    expect(screen.getByText("Ada Admin changed sdr")).toBeInTheDocument();
    expect(screen.getByText("Bulk action")).toBeInTheDocument();
    expect(screen.getByText(/Sam Sdr → Rae Rep/)).toBeInTheDocument();
    expect(screen.getByText("Ada Admin added a note")).toBeInTheDocument();
    expect(screen.getByText("Met at the Austin event")).toBeInTheDocument();
    // A backfilled add names the uploader the log worked out, and says how.
    expect(screen.getByText("Sipra Palta added the prospect")).toBeInTheDocument();
    expect(screen.getByText("Before the log started")).toBeInTheDocument();
    expect(screen.getByText(/Going by who uploaded the batch file "accounts_sg.csv"/)).toBeInTheDocument();
    expect(screen.getByText(/2025/)).toBeInTheDocument();
  });

  it("shows a changed follow-up as a time in the reader's zone, not the stored UTC string", () => {
    render(<ProspectHistory prospectId="call" options={undefined} />);

    expect(document.body.textContent).toContain(`Next follow-up: empty → ${formatDateTime("2026-10-29T17:00:00Z")}`);
    expect(document.body.textContent).not.toContain("2026-10-29T17");
  });

  it("says so when the backfill couldn't tell who added the prospect", () => {
    render(<ProspectHistory prospectId="unknown" options={undefined} />);

    expect(screen.getByText("Added before the activity log started; who added it wasn't recorded")).toBeInTheDocument();
    expect(screen.queryByText(/The system/)).not.toBeInTheDocument();
  });
});
