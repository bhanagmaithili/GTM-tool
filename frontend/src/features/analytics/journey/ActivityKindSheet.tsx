import { useState } from "react";

import { useGetAnalyticsMineActivity, useGetAnalyticsTeamActivity } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsMineActivityKind, RepActivity } from "@/shared/api/generated/model";

/** What the Responded panel needs of a person's numbers: the Sales and the Partnerships pages both have it. */
export type AnsweredNumbers = Pick<RepActivity, "responded" | "positive" | "negative" | "connected" | "email_replies" | "linkedin_replies">;
import { formatNumber } from "@/shared/lib/format";
import { Dialog } from "@/shared/ui";
import { answeredLabel } from "../answered";
import { chip } from "../chip";
import { ActivityRowsList, PAGE, useActivityQuery, type ActivityChannel } from "../ActivityRowsList";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

type Tone = "positive" | "negative";

export interface KindDrill {
  kind: GetAnalyticsMineActivityKind;
  repId: string;
  repName: string;
  /** The whole team's list (the team line): no one rep. */
  team?: boolean;
  title: string;
  connected?: boolean;
  tone?: Tone;
  /** Opened from Responded: shows the way in (calls, email, LinkedIn) as buttons, each with its own number. */
  row?: AnsweredNumbers;
}


const CHANNEL: Record<GetAnalyticsMineActivityKind, ActivityChannel[]> = {
  calls: ["call"], emails: ["email"], email_replies: ["email"], email_bounced: ["email"], linkedin_connects: ["linkedin"], linkedin_accepted: ["linkedin"], linkedin_messages: ["linkedin"], linkedin_replies: ["linkedin"],
  responded: ["email", "linkedin", "call"],
};

interface Way {
  label: string;
  kind: GetAnalyticsMineActivityKind;
  connected?: boolean;
  count: (row: AnsweredNumbers) => number;
  tones: boolean;
}

const WAYS: Way[] = [
  { label: "Everyone who answered", kind: "responded", count: (r) => r.responded, tones: true },
  { label: "Connected calls", kind: "calls", connected: true, count: (r) => r.connected, tones: false },
  { label: "Email replies", kind: "email_replies", count: (r) => r.email_replies ?? 0, tones: true },
  { label: "LinkedIn replies", kind: "linkedin_replies", count: (r) => r.linkedin_replies ?? 0, tones: true },
];


/** The lines one Activity number counts: the list is the pass that counted them, so its total is the number the click came from. A line with text opens to show it. */
export function ActivityKindSheet({ drill, scope, onClose }: { drill: KindDrill; scope: AnalyticsScope; onClose: () => void }) {
  const controls = useActivityQuery();
  const [kind, setKind] = useState(drill.kind);
  const [connected, setConnected] = useState(Boolean(drill.connected));
  const [tone, setTone] = useState<Tone | undefined>(drill.tone);
  const way = WAYS.find((w) => w.kind === kind && Boolean(w.connected) === connected);
  const params = {
    kind, ...(connected ? { connected: true } : {}), ...(tone && (!drill.row || way?.tones) ? { tone } : {}),
    ...v2Params(scope), q: controls.query.q || undefined, channel: controls.query.channel || undefined, offset: controls.query.offset, limit: PAGE,
  };
  const mine = useGetAnalyticsMineActivity({ ...params, user_id: drill.repId || undefined }, { query: { enabled: !drill.team } });
  const team = useGetAnalyticsTeamActivity(params, { query: { enabled: Boolean(drill.team) } });
  const { data, isLoading, isError } = drill.team ? team : mine;
  const title = drill.row ? [way?.label ?? drill.title, tone ? (tone === "positive" ? "positive" : "negative") : ""].filter(Boolean).join(" · ") : drill.title;
  const heading = `${title} · ${drill.repName}${data ? `: ${formatNumber(data.all_total)}` : ""}`;
  return (
    <Dialog open side="right" className="w-[min(46rem,100vw)]" onOpenChange={(open) => !open && onClose()} title={heading} description={drill.row ? `${answeredLabel(drill.row.responded, drill.row.positive, drill.row.negative)} · ${scopeLabel(scope)}` : scopeLabel(scope)}>
      {drill.row ? (
        <div className="mb-3 flex flex-col gap-2">
          <div className="flex flex-wrap gap-2" role="group" aria-label="How they answered">
            {WAYS.map((w) => (
              <button key={w.label} type="button" className={chip(w === way)} onClick={() => { setKind(w.kind); setConnected(Boolean(w.connected)); if (!w.tones) setTone(undefined); }}>
                {w.label} ({formatNumber(w.count(drill.row as AnsweredNumbers))})
              </button>
            ))}
          </div>
          {way?.tones ? (
            <div className="flex flex-wrap gap-2" role="group" aria-label="Their latest outcome">
              <button type="button" className={chip(!tone)} onClick={() => setTone(undefined)}>All outcomes</button>
              <button type="button" className={chip(tone === "positive")} onClick={() => setTone("positive")}>Positive</button>
              <button type="button" className={chip(tone === "negative")} onClick={() => setTone("negative")}>Negative</button>
            </div>
          ) : null}
        </div>
      ) : null}
      <ActivityRowsList data={data} isLoading={isLoading} isError={isError} controls={controls} channels={drill.row ? CHANNEL[kind] : CHANNEL[kind]} />
    </Dialog>
  );
}
