import type { DealOptions } from "@/shared/api/generated/model";
import { stageLabel } from "./labels";

export interface Phase {
  key: string;
  label: string;
  /** Stage ids, in pipeline order. */
  stages: string[];
}

/** The open stages in the workspace's own funnel groups (Settings → Pipeline): before ToFU, ToFU and MoFU, in pipeline order. */
export function openPhases(options: DealOptions | undefined): Phase[] {
  const active = options?.funnel.active ?? [];
  const tofu = new Set(options?.funnel.tofu ?? []);
  const mofu = new Set(options?.funnel.mofu ?? []);
  return [
    { key: "early", label: "Early", stages: active.filter((stage) => !tofu.has(stage) && !mofu.has(stage)) },
    { key: "tofu", label: "ToFU", stages: active.filter((stage) => tofu.has(stage)) },
    { key: "mofu", label: "MoFU", stages: active.filter((stage) => mofu.has(stage)) },
  ].filter((phase) => phase.stages.length);
}

/** Stage id → its name as people read it. */
export function stageNames(options: DealOptions | undefined): Record<string, string> {
  return Object.fromEntries((options?.stages ?? []).map((stage) => [stage.id, stageLabel(stage.label)]));
}

/** Sorts anything keyed by stage into pipeline order; unknown stages go last. */
export function byPipelineOrder<T>(items: T[], key: (item: T) => string, order: string[]): T[] {
  const rank = (stage: string) => (order.includes(stage) ? order.indexOf(stage) : order.length);
  return [...items].sort((a, b) => rank(key(a)) - rank(key(b)));
}
