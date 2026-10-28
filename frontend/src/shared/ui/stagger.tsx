import type { HTMLAttributes } from "react";

import { cn } from "@/shared/lib/cn";
import { useFirstPaint } from "./motion";

interface StaggerProps extends HTMLAttributes<HTMLElement> {
  as?: "div" | "ul" | "ol";
  /** False while the list shows placeholders: the entrance waits for its real items. */
  ready?: boolean;
}

/** A list whose items rise in one after another on its first paint, and never again on a refetch. */
export function Stagger({ as: Component = "div", ready = true, className, ...props }: StaggerProps) {
  const entering = useFirstPaint(ready);
  return <Component className={cn(className, entering && "motion-stagger")} {...props} />;
}
