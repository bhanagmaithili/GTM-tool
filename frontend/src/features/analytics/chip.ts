import { cn } from "@/shared/lib/cn";

/** A pill that picks one of several lists: the picked one is tinted, with text that reads on both themes. */
export const chip = (on: boolean) => cn("rounded-full border px-3 py-1 text-xs font-medium", on ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-fg hover:bg-surface-hover");
