import { cn } from "@/shared/lib/cn";

/** The beacon.li wordmark: dark letters on light surfaces, white ones in dark mode (the green stays). */
export function BeaconWordmark({ className, onDark = false }: { className?: string; onDark?: boolean }) {
  return (
    <span className={cn("flex min-w-0 items-center", className)}>
      <img src="/beacon-wordmark.png" alt="beacon.li" className={cn("h-[18px] w-auto dark:hidden", onDark && "hidden")} />
      <img src="/beacon-wordmark-white.png" alt="beacon.li" className={cn("hidden h-[18px] w-auto dark:block", onDark && "block")} />
    </span>
  );
}
