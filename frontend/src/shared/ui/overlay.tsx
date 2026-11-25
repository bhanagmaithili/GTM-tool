import * as DialogPrimitive from "@radix-ui/react-dialog";
import * as MenuPrimitive from "@radix-ui/react-dropdown-menu";
import * as PopoverPrimitive from "@radix-ui/react-popover";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { X } from "lucide-react";
import { useEffect, useRef, type ComponentPropsWithoutRef, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { useSlidingIndicator } from "./motion";

/*
 * Dialogs, side sheets, menus, popovers, tabs and tooltips on Radix primitives,
 * so focus trapping, Escape, aria-modal and keyboard navigation come built in.
 * Each one animates in and out with the motion-* utilities (motion.css); Radix
 * waits for the closing animation before it unmounts.
 */

// The floating surface every menu, popover and picker shares.
export const floatingSurface = "z-[310] rounded-lg border border-line bg-surface-floating font-ui text-fg shadow-pop motion-float";

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  side?: "center" | "right";
  className?: string;
  /** At the top right, beside the close button. On a phone it drops under the title. */
  aside?: ReactNode;
  /** Cannot be closed: no close button, and neither Escape nor a click outside dismisses it. Whoever opens it closes it. */
  blocking?: boolean;
}

export function Dialog({ open, onOpenChange, title, description, children, footer, side = "center", className, aside, blocking }: DialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[300] bg-ink/25 backdrop-blur-[1px] motion-overlay dark:bg-black/55" />
        <DialogPrimitive.Content
          // A click in something docked over every page (the Aircall phone, data-over-dialogs) uses it; it doesn't close the dialog.
          onInteractOutside={(event) => {
            if (blocking || (event.target instanceof Element && event.target.closest("[data-over-dialogs]"))) event.preventDefault();
          }}
          onEscapeKeyDown={blocking ? (event) => event.preventDefault() : undefined}
          className={cn(
            "fixed z-[301] flex flex-col border-line bg-surface-floating font-ui text-fg shadow-modal focus:outline-none",
            side === "center"
              ? "top-1/2 left-1/2 max-h-[85vh] w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-xl border motion-dialog"
              : "top-0 right-0 h-full w-[min(34rem,100vw)] border-l motion-sheet",
            className,
          )}
        >
          <div className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
            <div className="min-w-0 flex-1">
              <DialogPrimitive.Title className="text-base font-semibold tracking-tight text-balance">{title}</DialogPrimitive.Title>
              {description ? (
                <DialogPrimitive.Description className="mt-1 text-sm text-pretty text-fg-muted">{description}</DialogPrimitive.Description>
              ) : null}
              {aside ? <div className="mt-1.5 sm:hidden">{aside}</div> : null}
            </div>
            {aside ? <div className="max-w-[55%] shrink-0 pt-0.5 max-sm:hidden">{aside}</div> : null}
            {blocking ? null : (
              <DialogPrimitive.Close
                className="-mt-0.5 -mr-1.5 grid size-7 shrink-0 place-items-center rounded-md text-fg-muted motion-press hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                aria-label="Close"
              >
                <X className="size-4" />
              </DialogPrimitive.Close>
            )}
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-4">{children}</div>
          {footer ? <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</div> : null}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export const Menu = MenuPrimitive.Root;
export const MenuTrigger = MenuPrimitive.Trigger;

export function MenuContent({ className, align = "end", ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Content>) {
  return (
    <MenuPrimitive.Portal>
      <MenuPrimitive.Content
        sideOffset={4}
        align={align}
        className={cn(floatingSurface, "min-w-48 p-1", className)}
        {...props}
      />
    </MenuPrimitive.Portal>
  );
}

export function MenuItem({ className, ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Item>) {
  return (
    <MenuPrimitive.Item
      className={cn(
        "flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm text-fg outline-none select-none " +
          "data-[disabled]:pointer-events-none data-[disabled]:opacity-50 data-[highlighted]:bg-surface-overlay active:bg-line [&_svg]:size-4 [&_svg]:text-fg-muted",
        className,
      )}
      {...props}
    />
  );
}

export function MenuLabel({ className, ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Label>) {
  return <MenuPrimitive.Label className={cn("px-2 pt-1.5 pb-1 text-2xs font-medium text-fg-subtle", className)} {...props} />;
}

export function MenuSeparator({ className, ...props }: ComponentPropsWithoutRef<typeof MenuPrimitive.Separator>) {
  return <MenuPrimitive.Separator className={cn("-mx-1 my-1 h-px bg-line", className)} {...props} />;
}

export const Popover = PopoverPrimitive.Root;
export const PopoverTrigger = PopoverPrimitive.Trigger;
export const PopoverAnchor = PopoverPrimitive.Anchor;

export function PopoverContent({ className, align = "start", ...props }: ComponentPropsWithoutRef<typeof PopoverPrimitive.Content>) {
  return (
    <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
        align={align}
        sideOffset={4}
        className={cn(floatingSurface, "focus:outline-none", className)}
        {...props}
      />
    </PopoverPrimitive.Portal>
  );
}

export const Tabs = TabsPrimitive.Root;

const TAB_INDICATOR = "[role='tab'][data-state='active'] > [data-tab-indicator]";

/** The row of tabs; the active tab's underline slides to the next one. Tabs that don't fit scroll sideways rather
 * than wrap (a phone, a side panel), and a deep-linked tab starts in view. The line under them is an inset shadow,
 * so scrolling can't clip the active underline that sits on it. */
export function TabsList({ className, ...props }: ComponentPropsWithoutRef<typeof TabsPrimitive.List>) {
  const list = useRef<HTMLDivElement>(null);
  useSlidingIndicator(list, TAB_INDICATOR);
  useEffect(() => {
    const row = list.current;
    const active = row?.querySelector<HTMLElement>("[role='tab'][data-state='active']");
    if (!row || !active || row.scrollWidth <= row.clientWidth) return;
    row.scrollLeft += active.getBoundingClientRect().left - row.getBoundingClientRect().left - (row.clientWidth - active.offsetWidth) / 2;
  }, []);
  return (
    <TabsPrimitive.List
      ref={list}
      className={cn(
        "flex items-center gap-5 overflow-x-auto overscroll-x-contain shadow-[inset_0_-1px_0_var(--color-line)] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        className,
      )}
      {...props}
    />
  );
}

export function TabsTrigger({ className, children, ...props }: ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "group/tab relative inline-flex h-9 shrink-0 items-center gap-1.5 rounded-sm text-sm whitespace-nowrap text-fg-muted transition-colors duration-(--ui-duration-fast) hover:text-fg " +
          "focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset focus-visible:outline-none data-[state=active]:font-medium data-[state=active]:text-accent",
        className,
      )}
      {...props}
    >
      {children}
      <span
        aria-hidden
        data-tab-indicator
        className="pointer-events-none absolute inset-x-0 bottom-0 h-0.5 origin-left rounded-full bg-accent opacity-0 group-data-[state=active]/tab:opacity-100"
      />
    </TabsPrimitive.Trigger>
  );
}

export const TabsContent = TabsPrimitive.Content;

export const TooltipProvider = TooltipPrimitive.Provider;

export function Tooltip({ content, children, side }: { content: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  return (
    <TooltipPrimitive.Root delayDuration={300}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          side={side}
          sideOffset={6}
          className="z-[320] max-w-xs rounded-md bg-ink px-2 py-1 font-ui text-xs text-pretty text-ink-fg shadow-pop motion-float [--ui-float-duration:var(--ui-duration-fast)]"
        >
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}
