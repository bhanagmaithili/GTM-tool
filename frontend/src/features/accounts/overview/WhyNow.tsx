import { CalendarDays, Handshake } from "lucide-react";
import { Link } from "react-router-dom";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import { useGetAccountSignals, useGetAccountSourcing } from "@/shared/api/generated/accounts/accounts";
import { useListAccountEvents } from "@/shared/api/generated/events/events";
import { formatRelative } from "@/shared/lib/format";
import type { ReactNode } from "react";

function Line({ mark, source, children }: { mark: ReactNode; source?: string; children: ReactNode }) {
  return (
    <li className="flex items-start gap-1.5 text-sm">
      <span className="mt-0.5 shrink-0">{mark}</span>
      <span className="min-w-0 flex-1">{children}</span>
      {source ? <span className="shrink-0 pt-0.5 text-xs whitespace-nowrap text-fg-subtle">{source}</span> : null}
    </li>
  );
}

const agentMark = <ZippyMark className="size-3.5" />;
const MOST = 3;

interface Props {
  accountId: string;
  /** "Check intent now" for people who may run it; it says what it does. */
  onCheck?: () => void;
  onEvidence: () => void;
}

/** Why now, one line each with its source and how fresh it is. Everything behind them is one click away. */
export function WhyNow({ accountId, onCheck, onEvidence }: Props) {
  const signals = useGetAccountSignals(accountId).data;
  const sourcing = useGetAccountSourcing(accountId).data;
  const events = useListAccountEvents(accountId).data;
  const intent = signals?.intent;
  const checked = intent?.checked_at ? `Intent · ${formatRelative(intent.checked_at)}` : "Intent";
  const top = intent?.signals.find((signal) => signal.polarity !== "negative");
  const upcoming = (events ?? []).find((event) => event.upcoming);
  const sourcingLine = sourcing?.intent_why || sourcing?.icp_why;
  const intro = signals?.warm_intros[0];
  const evidence = (intent?.signals.length ?? 0) + (intent?.alert ? 1 : 0) + (sourcing ? 1 : 0) + (signals?.recotap ? 1 : 0) + (events?.length ?? 0) + (signals?.warm_intros.length ?? 0);
  const nothing = !intent?.alert && !top && !sourcingLine && !upcoming && !intro;
  const lines = [
    intent?.alert ? (
      <Line key="alert" mark={agentMark} source={checked}>
        <span className="font-medium text-fg">{intent.alert.title}</span>
        {intent.alert.why_now ? <span className="block truncate text-fg-muted">{intent.alert.why_now}</span> : null}
        {intent.alert.next_step ? <span className="block truncate text-fg-muted">Next: {intent.alert.next_step}</span> : null}
      </Line>
    ) : top ? (
      <Line key="signal" mark={agentMark} source={[checked, top.date].filter(Boolean).join(" · ")}>
        <span className="block truncate text-fg">{top.detail}</span>
      </Line>
    ) : null,
    sourcingLine ? (
      <Line key="sourcing" mark={agentMark} source={sourcing?.created_at ? `Sourcing · ${new Date(sourcing.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : "Sourcing"}>
        <span className="block truncate text-fg">{sourcingLine}</span>
      </Line>
    ) : null,
    upcoming ? (
      <Line key="event" mark={<CalendarDays aria-hidden className="size-3.5 text-fg-muted" />} source={upcoming.event_date ?? undefined}>
        <span className="text-fg">
          {upcoming.event} · {upcoming.role}
          {upcoming.beacon_attending ? " · we're going" : ""}
        </span>
      </Line>
    ) : null,
    intro ? (
      <Line key="intro" mark={<Handshake aria-hidden className="size-3.5 text-fg-muted" />}>
        <span className="text-fg">
          Warm intro via {intro.through} →{" "}
          <Link to={`/prospects/${intro.to.id}`} className="hover:underline">
            {intro.to.name}
          </Link>{" "}
          (strength {intro.strength} of 5)
        </span>
      </Line>
    ) : null,
  ].filter(Boolean);

  return (
    <section data-tour="account-why" aria-label="Why now">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Why now</h2>
        {evidence ? (
          <button type="button" data-tour="account-evidence" onClick={onEvidence} className="text-xs text-accent hover:underline">
            Evidence ({evidence}) →
          </button>
        ) : null}
      </div>
      {nothing ? (
        <p className="text-sm text-fg-muted">
          No signals yet. Intent 1 hasn't checked this account.
          {onCheck ? (
            <>
              {" "}
              <button type="button" onClick={onCheck} className="text-accent hover:underline">
                Check intent now
              </button>
            </>
          ) : null}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {lines.slice(0, MOST)}
        </ul>
      )}
    </section>
  );
}
