import type { ReactNode } from "react";

import { humanise } from "./logistics/shared";

const MAX_DEPTH = 3;

function plain(value: unknown): string {
  if (value === null || value === undefined || value === "") return "None";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return value.toLocaleString();
  return String(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** How many figures the summary holds (for the section count). */
export function fitFigureCount(value: unknown): number {
  return isRecord(value) ? Object.keys(value).length : 0;
}

function Rows({ value, depth }: { value: Record<string, unknown>; depth: number }): ReactNode {
  return (
    <dl className={depth ? "mt-1 space-y-1 border-l border-line-subtle pl-3" : "space-y-1"}>
      {Object.entries(value).map(([key, item]) => (
        <div key={key} className="min-w-0 break-words">
          <dt className="inline text-fg-muted">{humanise(key)}: </dt>
          <dd className="inline text-fg">{<Value value={item} depth={depth + 1} />}</dd>
        </div>
      ))}
    </dl>
  );
}

function Value({ value, depth }: { value: unknown; depth: number }): ReactNode {
  if (Array.isArray(value)) {
    if (value.every((one) => !isRecord(one) && !Array.isArray(one))) return value.length ? value.map(plain).join(", ") : "None";
    return <ul className="mt-1 list-disc space-y-1 pl-5">{value.map((one, index) => <li key={index}><Value value={one} depth={depth + 1} /></li>)}</ul>;
  }
  if (isRecord(value)) return depth >= MAX_DEPTH ? `${Object.keys(value).length} details` : <Rows value={value} depth={depth} />;
  return plain(value);
}

/** The fit summary as readable lines ("Accounts: 12"), never as raw JSON. */
export function FitSummary({ summary }: { summary: unknown }) {
  if (!isRecord(summary) || !Object.keys(summary).length) {
    return <p className="text-sm text-fg-muted">The fit summary (how many of our accounts and the right people attend) will show here once it is built.</p>;
  }
  return <div className="text-sm"><Rows value={summary} depth={0} /></div>;
}
