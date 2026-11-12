import { ChevronDown, Lock, X } from "lucide-react";
import { slug } from "../anchors";
import { useState } from "react";

import type { FlagGroupRead, StageRead, StageReadFunnel } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, Input, Segmented, Select, Tag, Tooltip } from "@/shared/ui";
import { ColorPicker } from "../ui/ColorPicker";
import { FlagGroups } from "../ui/FlagGroups";

/** A stage as edited: `key` stays put while it's dragged; new stages have no id until saved. */
export type StageDraft = Omit<StageRead, "id"> & { id?: string; key: string };

const FUNNEL: { value: string; label: string }[] = [
  { value: "", label: "Not in the funnel" },
  { value: "tofu", label: "TOFU" },
  { value: "mofu", label: "MOFU" },
  { value: "bofu", label: "BOFU" },
];

function whyLocked(stage: StageDraft): string | null {
  if (stage.built_in) return "Backlog stays: the app keeps it.";
  const held = stage.deals + stage.trashed;
  if (!held) return null;
  const trash = stage.trashed ? `, ${stage.trashed} of them in Trash` : "";
  return `Move its ${held} deal${held === 1 ? "" : "s"}${trash} to another stage first.`;
}

interface Props {
  stage: StageDraft;
  groups: FlagGroupRead[];
  disabled: boolean;
  onChange: (stage: StageDraft) => void;
  onRemove: () => void;
  onExclusive: (flag: string) => void;
}

/** One stage: its name and colour, whether it's open, its funnel step, stage limit and win odds, and (opened) its rules. */
export function StageRow({ stage, groups, disabled, onChange, onRemove, onExclusive }: Props) {
  const [open, setOpen] = useState(false);
  const rules = Object.values(stage.rules ?? {}).filter(Boolean).length;
  const locked = whyLocked(stage);
  const percent = Math.round((stage.probability ?? 0) * 100);
  return (
    <div data-setting={stage.label ? slug(stage.label) : undefined} className="flex flex-col gap-2 border-b border-line-subtle py-2.5">
      <div className="flex items-start gap-2">
        <ColorPicker value={stage.color} onChange={(color) => onChange({ ...stage, color })} disabled={disabled} />
        <Input
          aria-label="Stage name"
          placeholder="Stage name"
          value={stage.label}
          disabled={disabled}
          onChange={(event) => onChange({ ...stage, label: event.target.value })}
          className="h-8 min-w-0 flex-1"
        />
        <Tooltip content={stage.trashed ? `${stage.trashed} more in Trash` : "Live deals in this stage"}>
          <span className="mt-1.5 shrink-0">
            <Tag color={stage.deals ? "blue" : "gray"}>{`${stage.deals} deal${stage.deals === 1 ? "" : "s"}`}</Tag>
          </span>
        </Tooltip>
        {locked ? (
          <Tooltip content={locked}>
            <span className="mt-1.5 inline-flex shrink-0 items-center gap-1 text-xs text-fg-subtle">
              <Lock aria-hidden className="size-3.5" />
              <span className="hidden sm:inline">{stage.built_in ? "Built in" : "In use"}</span>
            </span>
          </Tooltip>
        ) : disabled ? null : (
          <Tooltip content="Remove this stage">
            <Button size="icon" variant="ghost" onClick={onRemove} aria-label={`Remove ${stage.label || "stage"}`}>
              <X />
            </Button>
          </Tooltip>
        )}
      </div>
      <div className="ml-9 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-fg-muted">
        <Segmented
          label="Open or closed"
          value={stage.group}
          disabled={disabled}
          onChange={(group) => onChange({ ...stage, group, stall_days: group === "closed" ? null : stage.stall_days })}
          options={[
            { value: "active", label: "Open" },
            { value: "closed", label: "Closed" },
          ]}
        />
        <Select
          aria-label="Funnel step"
          value={stage.funnel ?? ""}
          disabled={disabled}
          onChange={(event) => onChange({ ...stage, funnel: (event.target.value || null) as StageReadFunnel | null })}
          className="h-7 w-auto text-xs"
        >
          {FUNNEL.map((step) => (
            <option key={step.value} value={step.value}>
              {step.label}
            </option>
          ))}
        </Select>
        {stage.group === "active" ? (
          <label className="flex items-center gap-1.5">
            Stage limit
            <Input
              type="number"
              aria-label="Business days a deal may sit in this stage"
              placeholder="never"
              min={1}
              max={365}
              value={stage.stall_days ?? ""}
              disabled={disabled}
              onChange={(event) => {
                const days = Math.round(Number(event.target.value));
                onChange({ ...stage, stall_days: event.target.value === "" || !Number.isFinite(days) ? null : Math.min(365, Math.max(1, days)) });
              }}
              className="h-7 w-20 tabular-nums"
            />
            days
          </label>
        ) : null}
        <label className="flex items-center gap-1.5">
          Win odds
          <Input
            type="number"
            aria-label="Win odds, percent"
            min={0}
            max={100}
            value={percent}
            disabled={disabled}
            onChange={(event) => {
              const value = Math.round(Number(event.target.value));
              onChange({ ...stage, probability: Number.isFinite(value) ? Math.min(100, Math.max(0, value)) / 100 : 0 });
            }}
            className="h-7 w-20 tabular-nums"
          />
          %
        </label>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="inline-flex items-center gap-1 rounded-md px-1 py-0.5 text-fg-muted hover:bg-surface-overlay hover:text-fg"
        >
          {rules ? `${rules} rule${rules === 1 ? "" : "s"}` : "No rules"}
          <ChevronDown aria-hidden className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        </button>
      </div>
      {open ? (
        <div className="ml-9 rounded-md bg-surface-raised px-3 py-2.5">
          <p className="mb-2 text-xs text-fg-muted">What a rep is asked for when moving a deal here, and how the stage counts in win rates.</p>
          <FlagGroups groups={groups} flags={stage.rules ?? {}} disabled={disabled} onChange={(next) => onChange({ ...stage, rules: next })} onExclusive={onExclusive} />
        </div>
      ) : null}
    </div>
  );
}
