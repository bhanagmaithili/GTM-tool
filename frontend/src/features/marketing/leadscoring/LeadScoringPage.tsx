import { ArrowLeft, Star } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";

import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Button, Card, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, Toolbar, toast } from "@/shared/ui";
import { type Band, useMeCan, useNotAFit, usePeople, useRecompute } from "./leadScoringApi";
import { EmailReplies } from "./EmailReplies";
import { useReplyCount } from "./emailRepliesApi";
import { NotAFitReview } from "./NotAFitReview";
import { RulesEditor } from "./RulesEditor";
import { WhyDialog } from "./WhyDialog";

const BANDS: [Band, string][] = [["hot", "Hot"], ["ready_for_sdr", "Ready for SDR"], ["p1_nurture", "P1 nurture"], ["p2_low_priority", "P2 low priority"], ["disqualified", "Disqualified"]];
const COLOR = { hot: "red", ready_for_sdr: "green", p1_nurture: "blue", p2_low_priority: "gray", disqualified: "gray" } as const;

/** Marketing > Workflows > Lead scoring (v0): who is Hot, Ready for SDR, nurture, low priority or disqualified, with the score behind every person. Scoring only sets a band: nothing is sent to an ad platform. For marketing admins. */
export default function LeadScoringPage() {
  const me = useMe().data;
  const allowed = !me || meCan(me, "marketing_admin") || meCan(me, "marketing_workspace");
  const [params] = useSearchParams();  // a bell opens the item itself: ?tab=not-a-fit, ?tab=replies, ?tab=rules, ?lead=<id>
  const [view, setView] = useState<"people" | "review" | "replies" | "rules">(() => ({ "not-a-fit": "review", replies: "replies", rules: "rules" } as const)[params.get("tab") ?? ""] ?? "people");
  const [band, setBand] = useState<Band | null>(null);
  const [open, setOpen] = useState<string | null>(() => params.get("lead"));
  const list = usePeople(band);
  const recompute = useRecompute();
  const can = useMeCan().data;
  const toSort = useReplyCount().data?.to_sort_mine;
  const waiting = useNotAFit().data?.length;
  if (!allowed) return <Navigate to="/marketing" replace />;
  const counts = list.data?.counts;
  return (
    <Page>
      <PageHeader
        icon={<IconMark><Star /></IconMark>}
        eyebrow={<Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-3.5" /> Back</Link>}
        title="Lead scoring"
        description="Fit (profile) plus intent (activity) decides who is Hot, Ready for SDR, nurture or low priority. Scoring only sets a band; nothing is sent to an ad platform."
        actions={can?.rules ? <Button variant="secondary" loading={recompute.isPending} onClick={() => recompute.mutate(undefined, { onSuccess: (r) => toast.success(`${r.scored} leads scored.`), onError: () => toast.error("Scoring did not run. Try again.") })}>Score leads now</Button> : undefined}
/>
      <Toolbar>
        <Button size="sm" variant={view === "people" ? "primary" : "secondary"} onClick={() => setView("people")}>Scored people</Button>
        <Button size="sm" variant={view === "review" ? "primary" : "secondary"} onClick={() => setView("review")}>Not a fit, to review{waiting ? ` ${waiting}` : ""}</Button>
        <Button size="sm" variant={view === "replies" ? "primary" : "secondary"} onClick={() => setView("replies")}>Email replies to sort{toSort ? ` ${toSort}` : ""}</Button>
        <Button size="sm" variant={view === "rules" ? "primary" : "secondary"} onClick={() => setView("rules")}>Rules</Button>
      </Toolbar>
      <div className="flex flex-col gap-4 p-4 md:p-6">
        {view === "rules" ? <RulesEditor /> : view === "replies" ? <EmailReplies /> : view === "review" ? <NotAFitReview /> : (
          <>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Band">
              <Button size="sm" variant={band === null ? "primary" : "secondary"} onClick={() => setBand(null)}>All</Button>
              {BANDS.map(([key, label]) => (
                <Button key={key} size="sm" variant={band === key ? "primary" : "secondary"} onClick={() => setBand(key)}>{label}{counts ? ` ${counts[key] ?? 0}` : ""}</Button>
              ))}
            </div>
            {list.error ? <ErrorState title="Lead scores could not be loaded" /> : list.isLoading || !list.data ? <Skeleton className="h-48" /> : !list.data.items.length ? (
              <EmptyState title="No scored leads yet" description="Press Score leads now to score the leads of the last six months." />
            ) : (
              <Card>
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">Person</th><th>Source</th><th>Band</th><th className="text-right">Profile</th><th className="text-right">Activity</th><th className="pr-4 text-right">Combined</th></tr></thead>
                  <tbody>
                    {list.data.items.map((p) => (
                      <tr key={p.lead_id} className="border-t border-line-subtle">
                        <td className="px-4 py-2"><button type="button" className="text-left font-medium underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => setOpen(p.lead_id)}>{p.name}</button><div className="text-xs text-fg-muted">{[p.title, p.company].filter(Boolean).join(" at ")}</div></td>
                        <td className="text-xs text-fg-muted">{p.source ?? ""}</td>
                        <td><Tag color={COLOR[p.band]}>{p.band_label}</Tag>{p.pushed ? <span className="ml-1 text-xs text-fg-muted">pushed</span> : null}</td>
                        <td className="text-right">{p.profile ?? <span className="text-fg-muted">Not enough data</span>}</td>
                        <td className="text-right">{p.activity}</td>
                        <td className="pr-4 text-right font-medium">{p.combined ?? ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </>
        )}
      </div>
      {open ? <WhyDialog leadId={open} onClose={() => setOpen(null)} /> : null}
    </Page>
  );
}
