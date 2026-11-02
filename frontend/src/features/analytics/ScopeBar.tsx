import { useQuery } from "@tanstack/react-query";
import { CalendarRange, RefreshCw, X } from "lucide-react";
import { useState } from "react";

import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { listPods } from "@/shared/api/legacyDashboard";
import { cn } from "@/shared/lib/cn";
import { formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Input, MultiSelect, Popover, PopoverContent, PopoverTrigger, Segmented, SelectChip, Tooltip } from "@/shared/ui";
import { resolveCustomRange } from "./customRange";
import { utc } from "./labels";
import { ALL_TIME, GEOGRAPHIES, PRESETS, isCustom, scopeLabel, type AnalyticsScope } from "./useAnalyticsScope";
import { isOwner } from "@/shared/session/roles";

const FIVE_MINUTES = 5 * 60_000;
const same = (a: string[], b: string[]) => a.length === b.length && a.every((id) => b.includes(id));

function CustomRange({ scope, update }: { scope: AnalyticsScope; update: (patch: Partial<AnalyticsScope>) => void }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState({ from: scope.from, to: scope.to });
  const { range, error } = resolveCustomRange(draft.from, draft.to);
  const active = isCustom(scope);
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        if (next) setDraft({ from: scope.from, to: scope.to });
        setOpen(next);
      }}
    >
      <PopoverTrigger asChild>
        <Button size="sm" variant={active ? "secondary" : "ghost"}>
          <CalendarRange /> {active ? scopeLabel(scope) : "Custom"}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-3">
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-fg-muted">
            From
            <Input type="date" value={draft.from} onChange={(event) => setDraft({ ...draft, from: event.target.value })} className="h-8" />
          </label>
          <label className="flex flex-col gap-1 text-xs text-fg-muted">
            To
            <Input type="date" value={draft.to} onChange={(event) => setDraft({ ...draft, to: event.target.value })} className="h-8" />
          </label>
        </div>
        {error ? (
          <p role="alert" className="mt-2 text-xs text-danger">
            {error}
          </p>
        ) : null}
        <div className="mt-3 flex justify-between gap-2">
          {active ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                update({ from: "", to: "" });
                setOpen(false);
              }}
            >
              <X /> Clear
            </Button>
          ) : (
            <span />
          )}
          <Button
            size="sm"
            variant="primary"
            disabled={!range}
            onClick={() => {
              if (!range) return;
              update({ from: range.from, to: range.to });
              setOpen(false);
            }}
          >
            Apply
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

interface Props {
  scope: AnalyticsScope;
  update: (patch: Partial<AnalyticsScope>) => void;
  /** When the numbers on screen were computed. */
  asOf?: string;
  refreshing?: boolean;
  onRefresh?: () => void;
  /** A rep's own page: the period is the only thing to choose. */
  periodOnly?: boolean;
}

/** One row of filters above everything they scope: period, people, geography. */
export function ScopeBar({ scope, update, asOf, refreshing, onRefresh, periodOnly }: Props) {
  const { data: me } = useMe();
  const superadmin = isOwner(me?.role);
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const pods = useQuery({ queryKey: ["analytics-pods"], queryFn: listPods, staleTime: FIVE_MINUTES });
  // A superadmin's own (developer) account never shows among the reps.
  const reps = (team ?? []).filter((member) => !(superadmin && isOwner(member.role)));
  const groups = [
    { value: "", label: "Everyone" },
    ...(me && !superadmin ? [{ value: "me", label: "Just me" }] : []),
    ...(pods.data ?? []).map((pod) => ({ value: pod.key, label: pod.label })),
  ];
  const group = !scope.reps.length ? "" : me && same(scope.reps, [me.id]) ? "me" : ((pods.data ?? []).find((pod) => same(scope.reps, pod.rep_ids))?.key ?? "custom");
  const preset = isCustom(scope) ? "" : String(PRESETS.find((p) => p.days === scope.windowDays)?.days ?? "");

  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2 md:px-6">
      <Segmented
        label="Period"
        options={PRESETS.map((p) => ({ value: String(p.days), label: p.label }))}
        value={preset}
        onChange={(days) => update({ windowDays: Number(days) })}
      />
      {!preset && !isCustom(scope) ? <span className="text-sm text-fg-muted">{scope.windowDays >= ALL_TIME ? "All" : `${scope.windowDays}d`}</span> : null}
      <CustomRange scope={scope} update={update} />
      {periodOnly ? null : (
        <>
      <span aria-hidden className="mx-1 hidden h-5 w-px bg-line sm:block" />
      <SelectChip
        label="Team"
        options={group === "custom" ? [...groups, { value: "custom", label: "Picked reps" }] : groups}
        value={group}
        onChange={(value) => update({ reps: value === "" ? [] : value === "me" && me ? [me.id] : ((pods.data ?? []).find((pod) => pod.key === value)?.rep_ids ?? scope.reps) })}
      />
      <MultiSelect
        label="Reps"
        options={reps.map((member) => ({ value: member.id, label: `${member.name} · ${member.role.toUpperCase()}` }))}
        value={scope.reps}
        onChange={(ids) => update({ reps: ids })}
      />
      <MultiSelect label="Geography" options={GEOGRAPHIES} value={scope.geo} onChange={(geo) => update({ geo })} />
        </>
      )}
      <div className="ml-auto flex items-center gap-2 text-xs text-fg-subtle">
        {asOf ? <span className="max-sm:hidden">As of {formatDateTime(utc(asOf))}</span> : null}
        {onRefresh ? (
          <Tooltip content="Recompute now instead of using numbers up to 45 seconds old">
            <Button size="icon" variant="ghost" aria-label="Refresh" disabled={refreshing} onClick={onRefresh}>
              <RefreshCw className={cn(refreshing && "animate-spin")} />
            </Button>
          </Tooltip>
        ) : null}
      </div>
    </div>
  );
}
