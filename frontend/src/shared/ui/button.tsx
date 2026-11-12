import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes } from "react";

import { cn } from "@/shared/lib/cn";
import { Spinner } from "./feedback";

// Green, with a darker bottom edge that flattens when pressed.
const GREEN =
  "bg-accent font-semibold text-accent-fg shadow-[0_2px_0_var(--ui-accent-edge),inset_0_1px_0_rgb(255_255_255/0.18)] hover:bg-accent-hover active:translate-y-px active:shadow-[0_1px_0_var(--ui-accent-edge)]";

// Pressing scales the button in a touch (motion-press); the focus ring stands 2px off it, so it shows on ink and blue too.
const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md font-medium whitespace-nowrap select-none motion-press " +
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-surface " +
    "disabled:pointer-events-none disabled:opacity-50 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        // Green: the one main action on a surface.
        primary: GREEN,
        // Green too; kept for create and AI actions.
        accent: GREEN,
        secondary: "border border-line bg-surface text-fg shadow-card hover:bg-surface-overlay",
        ghost: "text-fg-muted hover:bg-surface-overlay hover:text-fg",
        danger: "bg-danger text-ink-fg shadow-card hover:bg-danger-hover",
      },
      size: {
        xs: "h-6 px-2 text-xs [&_svg]:size-3",
        sm: "h-7 px-2.5 text-sm [&_svg]:size-3.5",
        md: "h-8 px-3 text-sm [&_svg]:size-4",
        icon: "size-7 [&_svg]:size-4",
        "icon-sm": "size-6 [&_svg]:size-3.5",
      },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, loading = false, disabled, children, ...props }, ref) => {
    const Component = asChild ? Slot : "button";
    return (
      <Component
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        disabled={asChild ? undefined : disabled || loading}
        aria-busy={loading || undefined}
        data-variant={variant ?? "secondary"}
        {...props}
      >
        {/* Slot needs exactly one child element, so asChild buttons get no spinner slot. */}
        {asChild ? (
          children
        ) : (
          <>
            {loading ? <Spinner className="size-3.5" /> : null}
            {children}
          </>
        )}
      </Component>
    );
  },
);
Button.displayName = "Button";
