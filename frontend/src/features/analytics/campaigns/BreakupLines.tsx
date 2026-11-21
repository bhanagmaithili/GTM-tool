import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

import type { ChannelLine, FunnelRow } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Skeleton } from "@/shared/ui";
import { NumberCells } from "../journey/NumberTable";
import { funnelColumns, type FunnelMeasure } from "./funnelColumns";
import { channelNode, type Breakups } from "./useBreakups";

/** Opens the people behind a number on a line: the line, its name with the channel, and the column. */
export type LineDrill = (
  line: ChannelLine,
  label: string,
  measure: FunnelMeasure,
) => void;

/** The arrow that opens a row in place. The tap target is 24px. */
export function Chevron({
  open,
  name,
  onClick,
  tour,
}: {
  open: boolean;
  name: string;
  onClick: () => void;
  tour?: string;
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={name}
      data-tour={tour}
      onClick={onClick}
      className="inline-flex size-6 shrink-0 items-center justify-center rounded text-fg-muted hover:bg-surface-overlay hover:text-fg"
    >
      <ChevronRight
        aria-hidden
        className={cn("size-4 transition-transform", open && "rotate-90")}
      />
    </button>
  );
}

const PINNED =
  "sticky left-0 z-[1] max-w-44 bg-surface-raised py-2 pr-4 text-left font-normal text-fg";
/** The pinned cell steps in 12px per level under the row's own 16px. */
const INDENT = { 1: "pl-7", 2: "pl-10" } as const;

function Line({
  line,
  level,
  min,
  lead,
  drill,
}: {
  line: ChannelLine;
  level: 1 | 2;
  min: number;
  lead: ReactNode;
  drill?: (measure: FunnelMeasure) => void;
}) {
  const columns = funnelColumns(
    min,
    drill ? (_row, measure) => drill(measure) : undefined,
  );
  return (
    <tr className={cn("border-l-4 bg-surface-raised", edge(line.channel))}>
      <th scope="row" className={cn(PINNED, INDENT[level])}>
        <span className="flex items-center gap-1">
          {lead}
          <span className="min-w-0">
            <span className="block truncate" title={line.label}>
              {line.label}
            </span>
            {line.note ? (
              <span className="block truncate text-xs text-fg-muted">
                {line.note}
              </span>
            ) : null}
            {line.answered?.map((text) => (
              <span key={text} className="block truncate text-xs text-fg-muted" title={text}>
                {text}
              </span>
            ))}
          </span>
        </span>
      </th>
      <NumberCells<FunnelRow> row={line} columns={columns} />
    </tr>
  );
}

/** A tint on the row's left edge by channel (calls, email, LinkedIn), the same in light and dark; the tone stays as text. */
export function edge(channel: string | null | undefined): string {
  const name = channel ?? "";
  if (name.startsWith("call")) return "border-l-amber-500/60";
  if (name.startsWith("email")) return "border-l-sky-500/60";
  if (name.includes("linkedin")) return "border-l-violet-500/60";
  return "border-l-transparent";
}

function Message({ span, children }: { span: number; children: ReactNode }) {
  return (
    <tr className="bg-surface-raised">
      <th scope="row" className={cn(PINNED, INDENT[1])}>
        {children}
      </th>
      <td colSpan={span} />
    </tr>
  );
}

/** A funnel row opened in place: one line per channel in the row's own columns, and each channel opened into one line per rep. */
export function BreakupLines({
  parent,
  state,
  min,
  span,
  drill,
}: {
  parent: string;
  state: Breakups;
  /** Under this many, a rate is marked "few". */
  min: number;
  /** How many number columns the table has. */
  span: number;
  /** Left out where there is no list of people, as on the row for all campaigns. */
  drill?: LineDrill;
}) {
  const lines = state.linesFor(parent);
  if (!lines)
    return (
      <Message span={span}>
        {state.loading ? (
          <Skeleton aria-label="Loading the channels" className="h-4 w-24" />
        ) : (
          <span className="text-xs text-fg-muted">Couldn't load the channels</span>
        )}
      </Message>
    );
  if (!lines.length)
    return (
      <Message span={span}>
        <span className="text-xs text-fg-muted">Nothing on any channel</span>
      </Message>
    );
  return lines.map((line) => {
    const node = channelNode(parent, line);
    const reps = state.repLevel ? (line.reps ?? []) : [];
    const open = reps.length > 0 && state.isOpen(node);
    return [
      <Line
        key={line.key}
        line={line}
        level={1}
        min={min}
        drill={drill && ((measure) => drill(line, line.label, measure))}
        lead={
          reps.length ? (
            <Chevron
              open={open}
              name={`Open ${line.label} by rep`}
              onClick={() => state.toggle(node)}
            />
          ) : (
            <span aria-hidden className="size-6 shrink-0" />
          )
        }
      />,
      ...(open ? reps : []).map((rep) => (
        <Line
          key={rep.key}
          line={rep}
          level={2}
          min={min}
          drill={
            drill &&
            ((measure) => drill(rep, `${line.label} · ${rep.label}`, measure))
          }
          lead={<span aria-hidden className="size-6 shrink-0" />}
        />
      )),
    ];
  });
}
