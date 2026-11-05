import { render, screen } from "@testing-library/react";
import { flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { AccountListItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { accountColumns } from "./accountColumns";

// The list endpoint's row, as /api/v2/accounts returns it for Coupa (Data, 5 Nov: marketing-only, channel Events).
const coupa = {
  id: "8d494b73-0000-0000-0000-000000000000", name: "Coupa", domain: "coupa.com", domain_unresolved: false, lead_origin: "marketing", marketing_channel: "Events", shared: false,
  is_customer: false, account_status: "in_progress", agent_intent_score: null, events: ["TSI Event"], priority_tag: null, high_intent_title: null,
} as unknown as AccountListItem;

function NameCell({ row, marketing }: { row: AccountListItem; marketing: boolean }) {
  const columns = accountColumns({ options: undefined, team: [], canAssign: false, marketing, canEdit: () => false, onStatus: () => undefined, from: "", channelLabel: (value) => value ?? "" }).filter((column) => column.id === "name_asc");
  const table = useReactTable({ data: [row], columns, getCoreRowModel: getCoreRowModel() });
  const cell = table.getRowModel().rows[0].getVisibleCells()[0];
  return <>{flexRender(cell.column.columnDef.cell, cell.getContext())}</>;
}

const show = (marketing: boolean) =>
  render(
    <MemoryRouter>
      <TooltipProvider>
        <NameCell row={coupa} marketing={marketing} />
      </TooltipProvider>
    </MemoryRouter>,
  );

describe("the Marketing badge on the Accounts row", () => {
  it("sits by the name, so it shows with the default columns (Verify, 5 Nov: Coupa had none)", () => {
    show(false);
    expect(screen.getByText("Marketing")).toBeInTheDocument();
  });

  it("isn't repeated in Marketing Inbound, where every row is marketing's", () => {
    show(true);
    expect(screen.queryByText("Marketing")).toBeNull();
  });
});
