import { cn } from "@/shared/lib/cn";

/** The beacon.li wordmark: dark letters on light surfaces, white ones in dark mode (the green stays). */
export function BeaconWordmark({ className }: { className?: string }) {
  return (
    <span className={cn("flex min-w-0 items-center", className)}>
      <img src="/beacon-wordmark.png" alt="beacon.li" className="h-[18px] w-auto dark:hidden" />
      <img src="/beacon-wordmark-white.png" alt="beacon.li" className="hidden h-[18px] w-auto dark:block" />
    </span>
  );
}
