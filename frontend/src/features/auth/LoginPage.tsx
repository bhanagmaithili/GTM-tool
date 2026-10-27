import { TriangleAlert } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { BeaconWordmark } from "@/app/shell/BeaconWordmark";
import { googleLoginUrl, loginErrorMessage } from "@/shared/session/signin";

/** Sign in with Google. The callback sends people back here with a reason when it didn't work. */
export default function LoginPage() {
  const [params] = useSearchParams();
  const error = loginErrorMessage(params.get("error"));
  return (
    <main data-ui="" className="grid min-h-dvh place-items-center bg-surface-raised px-4 py-10 font-ui text-fg">
      <div className="flex w-full max-w-sm flex-col items-center gap-6 rounded-xl border border-line bg-surface px-6 py-10 shadow-pop sm:px-10">
        <span className="grid size-12 place-items-center overflow-hidden rounded-xl bg-brand-tile ring-1 ring-brand/30">
          <img src="/beacon-logo.jpg" alt="" className="size-[78%] object-contain" />
        </span>
        <div className="flex flex-col items-center gap-1 text-center">
          <BeaconWordmark className="justify-center [&_img]:h-6" />
          <p className="text-sm text-fg-muted">The GTM workspace</p>
        </div>
        <div className="flex w-full flex-col gap-3">
          <h1 className="text-center text-base font-semibold tracking-tight">Sign in to your workspace</h1>
          {error ? (
            <p role="alert" className="flex items-start gap-2 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
              <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
              {error}
            </p>
          ) : null}
          <a
            href={googleLoginUrl()}
            className="flex h-11 items-center justify-center gap-3 rounded-lg border border-line bg-surface text-sm font-medium text-fg transition-colors hover:border-brand hover:bg-brand-soft focus-visible:ring-2 focus-visible:ring-brand focus-visible:outline-none"
          >
            <img src="/google-g.svg" alt="" className="size-[18px]" />
            Continue with Google
          </a>
          <p className="text-center text-xs text-fg-subtle">Use your Beacon Google account.</p>
        </div>
      </div>
    </main>
  );
}
