import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ColumnDef } from "@tanstack/react-table";
import { describe, expect, it, vi } from "vitest";

import { DataTable, Pagination } from "./data-table";

interface Row {
  id: string;
  name: string;
}

const columns: ColumnDef<Row, unknown>[] = [{ id: "name", header: "Name", accessorKey: "name" }];

describe("DataTable", () => {
  it("shows an error with a retry instead of an empty list", async () => {
    const onRetry = vi.fn();
    render(<DataTable columns={columns} rows={undefined} getRowId={(r) => r.id} error={new Error("down")} onRetry={onRetry} />);

    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load this list");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("shows the empty state only when loading finished with no rows", () => {
    const { rerender } = render(<DataTable columns={columns} rows={undefined} getRowId={(r) => r.id} isLoading />);
    expect(screen.queryByText("Nothing here yet")).not.toBeInTheDocument();

    rerender(<DataTable columns={columns} rows={[]} getRowId={(r) => r.id} />);
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
  });

  it("reports sorting clicks and row clicks", async () => {
    const onSortingChange = vi.fn();
    const onRowClick = vi.fn();
    const sortable: ColumnDef<Row, unknown>[] = [{ id: "name", header: "Name", accessorKey: "name", enableSorting: true }];
    render(
      <DataTable
        columns={sortable}
        rows={[{ id: "1", name: "Acme" }]}
        getRowId={(r) => r.id}
        onSortingChange={onSortingChange}
        onRowClick={onRowClick}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Name" }));
    await userEvent.click(screen.getByText("Acme"));

    expect(onSortingChange).toHaveBeenCalledWith([{ id: "name", desc: false }]);
    expect(onRowClick).toHaveBeenCalledWith({ id: "1", name: "Acme" });
  });
});

describe("Pagination", () => {
  it("shows the range and pages by the limit", async () => {
    const onOffsetChange = vi.fn();
    render(<Pagination total={120} limit={50} offset={50} onOffsetChange={onOffsetChange} />);

    expect(screen.getByText("51–100 of 120")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(onOffsetChange).toHaveBeenCalledWith(100);
  });
});
