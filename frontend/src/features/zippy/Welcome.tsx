import type { PageContext, ZippyStatus } from "@/shared/api/generated/model";
import { Skeleton } from "@/shared/ui";
import { ZippyMark } from "./ZippyMark";

const HELLO: Record<string, string> = {
  home: "Ask about your pipeline, your day or any record. I answer from the CRM and draft the busywork for you to approve.",
  deal: "I've got this deal open. Ask anything about it, or start with one of these.",
  account: "I've got this account open. Ask anything about it, or start with one of these.",
  prospect: "I've got this prospect open. Ask anything, or start with one of these.",
  meeting: "I've got this meeting open. Ask anything, or start with one of these.",
};

interface Props {
  name: string;
  page: PageContext | null;
  status: ZippyStatus | undefined;
  onStart: (key: string, label: string, ask: string) => void;
}

/** A new conversation: what Zippy can do here, and the starters for this page and role. */
export function Welcome({ name, page, status, onStart }: Props) {
  const where = page?.type ?? "home";
  return (
    <div className="flex flex-col gap-5 px-4 pt-8 pb-4">
      <div className="flex flex-col items-start gap-3">
        <ZippyMark className="size-9" live={status?.available} />
        <div>
          <p className="text-base font-semibold tracking-tight text-fg">{`Hi ${name.split(" ")[0]}`}</p>
          <p className="mt-1 text-sm text-fg-muted">{HELLO[where]}</p>
        </div>
      </div>
      {status && !status.available ? <p className="rounded-md border border-line bg-surface-raised px-3 py-2 text-sm text-fg-muted">{status.reason}</p> : null}
      {!status ? (
        <Skeleton className="h-32" />
      ) : status.starters.length ? (
        <div className="flex flex-col gap-1.5">
          {page?.label ? <p className="text-xs font-medium text-fg-muted">{page.label}</p> : null}
          {status.starters.map((starter) => (
            <button
              key={starter.key}
              type="button"
              disabled={!status.available}
              onClick={() => onStart(starter.key, starter.label, starter.ask)}
              className="group flex items-center gap-2.5 rounded-lg border border-line bg-surface px-3 py-2 text-left text-sm text-fg transition-colors hover:border-brand hover:bg-brand-soft disabled:cursor-default disabled:opacity-60"
            >
              <span aria-hidden className="size-1.5 shrink-0 rounded-[1px] bg-brand" />
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{starter.label}</span>
                <span className="block truncate text-xs text-fg-muted">{starter.ask}</span>
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
