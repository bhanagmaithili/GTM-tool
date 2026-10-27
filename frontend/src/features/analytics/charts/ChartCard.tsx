import { useState, type ReactNode } from "react";

import { Card, CardBody, CardHeader, Segmented, Tooltip } from "@/shared/ui";

export interface TableView {
  columns: string[];
  rows: (string | number)[][];
}

interface Props {
  title: string;
  icon?: ReactNode;
  /** What the chart counts and how, on hover of the title. */
  hint?: string;
  /** Controls beside the title, e.g. a breakdown toggle. */
  actions?: ReactNode;
  /** The same numbers as a table; offered as a Chart | Table switch. */
  table?: TableView;
  children: ReactNode;
  className?: string;
}

function Table({ view }: { view: TableView }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[24rem] text-sm">
        <thead>
          <tr className="border-b border-line-subtle text-xs text-fg-muted">
            {view.columns.map((column, index) => (
              <th key={column} className={index ? "px-2 py-1.5 text-right font-medium" : "px-2 py-1.5 text-left font-medium"}>
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {view.rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((value, index) => (
                <td key={index} className={index ? "px-2 py-1.5 text-right text-fg tabular-nums" : "px-2 py-1.5 text-fg"}>
                  {value}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A titled chart with its definition on hover and a table view of the same numbers. */
export function ChartCard({ title, icon, hint, actions, table, children, className }: Props) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const heading = (
    <span className="inline-flex items-center gap-2">
      {icon}
      {title}
    </span>
  );
  return (
    <Card className={className}>
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1.5 py-1.5"
        title={hint ? <Tooltip content={hint}>{heading}</Tooltip> : heading}
        actions={
          actions || table ? (
            <div className="flex flex-wrap items-center gap-2">
              {actions}
              {table ? (
                <Segmented
                  label="Show as"
                  options={[
                    { value: "chart", label: "Chart" },
                    { value: "table", label: "Table" },
                  ]}
                  value={view}
                  onChange={setView}
                />
              ) : null}
            </div>
          ) : undefined
        }
      />
      <CardBody>{view === "table" && table ? <Table view={table} /> : children}</CardBody>
    </Card>
  );
}
