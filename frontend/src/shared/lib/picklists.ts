import type { PicklistOption } from "@/shared/api/generated/model";
import type { MultiSelectOption, TagColor } from "@/shared/ui";
import { humanize } from "./format";

/*
 * Picklists come from the workspace (labels, colours, order, behaviour flags),
 * so pages read them instead of hard-coding values. See gtm/platform/picklists.py.
 */

type Options = PicklistOption[] | undefined;

export function optionFor(options: Options, value: string | null | undefined): PicklistOption | undefined {
  return value ? options?.find((option) => option.value === value) : undefined;
}

export function labelOf(options: Options, value: string | null | undefined): string | null {
  if (!value) return null;
  return optionFor(options, value)?.label ?? humanize(value);
}

export function colorOf(options: Options, value: string | null | undefined): TagColor {
  return (optionFor(options, value)?.color as TagColor | undefined) ?? "gray";
}

/** Whether the workspace gave this value a behaviour, e.g. "requires_reason". */
export function hasFlag(options: Options, value: string | null | undefined, flag: string): boolean {
  return Boolean(optionFor(options, value)?.flags?.[flag]);
}

export function filterOptions(options: Options): MultiSelectOption[] {
  return (options ?? []).map((option) => ({ value: option.value, label: option.label, color: option.color as TagColor | undefined }));
}
