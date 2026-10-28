import { BeaconWordmark } from "@/app/shell/BeaconWordmark";
import { Skeleton, Spinner } from "@/shared/ui";

/** While the app checks who's signed in and loads the shell: the wordmark on the shell's own surface, light or dark. */
export function BootScreen() {
  return (
    <div data-ui="" role="status" aria-label="Loading" className="flex h-dvh w-full flex-col items-center justify-center gap-5 bg-surface font-ui">
      <BeaconWordmark />
      <Spinner className="size-5" />
    </div>
  );
}

/** A page whose code is still loading, inside the shell so the sidebar and header stay put. */
export function PageLoading() {
  return (
    <div data-ui="" role="status" aria-label="Loading" className="flex flex-col gap-4 px-6 py-6">
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}
