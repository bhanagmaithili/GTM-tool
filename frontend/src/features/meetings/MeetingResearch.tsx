import { Link } from "react-router-dom";

import { asList, asSignal, scoreColor } from "@/features/sourcing/evidence";
import { tierColor, verdictTone } from "@/features/sourcing/runLabels";
import { useGetMeetingAgentResearch } from "@/shared/api/generated/meetings/meetings";
import type { AgentResearch, MeetingDetail } from "@/shared/api/generated/model";
import { humanize } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { Block } from "./BriefSections";
import { OlderAccountResearch } from "./OlderAccountResearch";
import { safeUrl, type Item } from "./research";
import { Bullets, Items } from "./ResearchItems";

const text = (value: unknown) => (typeof value === "string" && value.trim() ? value.trim() : null);
const score = (value: unknown) => (typeof value === "number" ? value : null);

function Sourcing({ found }: { found: AgentResearch }) {
  const r = found.research;
  const verdict = text(r.verdict);
  const tier = text(r.tier);
  const fit = score(r.icp_fit);
  const intent = score(r.intent);
  const signals = asList(r.key_signals).map(asSignal).filter((item) => item !== null);
  const personas = found.personas.map((person) => text(person) ?? text((person as { title?: unknown } | null)?.title)).filter((person): person is string => Boolean(person));
  return (
    <Block title="Why they're a target" hint="Sourcing Qualifier">
      <div className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          {verdict ? <Badge tone={verdictTone(verdict)}>{verdict}</Badge> : null}
          {tier ? <Tag color={tierColor(tier)}>Tier {tier}</Tag> : null}
          {fit !== null ? <Tag color={scoreColor(fit)}>ICP fit {fit}/10</Tag> : null}
          {intent !== null ? <Tag color={scoreColor(intent)}>Intent {intent}/10</Tag> : null}
          {text(r.fit_type) ? <Tag>{text(r.fit_type)}</Tag> : null}
          {found.motion ? <Tag color="blue">{found.motion}</Tag> : null}
          {found.package ? <Tag>{found.package}</Tag> : null}
        </div>
        {text(r.icp_why) ? (
          <p>
            <span className="font-medium">Why they fit:</span> {text(r.icp_why)}
          </p>
        ) : null}
        {text(r.intent_why) ? (
          <p>
            <span className="font-medium">Why now:</span> {text(r.intent_why)}
          </p>
        ) : null}
        {text(r.reason) ? <p className="text-fg-muted">{text(r.reason)}</p> : null}
        {signals.length ? (
          <div>
            <p className="font-medium">Key signals</p>
            <Bullets lines={signals.map((signal) => signal.detail)} />
          </div>
        ) : null}
        {personas.length ? (
          <p>
            <span className="font-medium">Who to reach:</span> {personas.join(", ")}
          </p>
        ) : null}
      </div>
    </Block>
  );
}

function signalItem(signal: Record<string, unknown>): Item {
  const when = text(signal.date) ?? text(signal.seen_at)?.slice(0, 10) ?? null;
  const kind = text(signal.type);
  return {
    title: text(signal.detail) ?? (kind ? humanize(kind) : "Signal"),
    snippet: [text(signal.person), signal.polarity === "negative" ? "Negative signal" : null].filter(Boolean).join(" · ") || null,
    url: safeUrl(signal.source_url),
    meta: [kind ? humanize(kind) : null, when].filter(Boolean).join(" · ") || null,
  };
}

function eventItem(event: Record<string, unknown>): Item {
  return { title: text(event.name) ?? "Event", snippet: text(event.location), url: safeUrl(event.source_url), meta: [text(event.role), text(event.date)?.slice(0, 10)].filter(Boolean).join(" · ") || null };
}

/** What the agents found about the account, the same read the Deal Assistant is sent. Anything older is folded away below it. */
export function MeetingResearch({ meeting: m }: { meeting: MeetingDetail }) {
  const agents = useGetMeetingAgentResearch(m.id, { query: { enabled: Boolean(m.account), staleTime: 60_000 } });
  if (!m.account) return <EmptyState title="No account linked" description="Link the account to see what the agents found about it." />;
  const found = agents.data;
  const nothing = found && !Object.keys(found.research).length && !found.motion && !found.signals.length && !found.events.length;
  return (
    <div className="flex flex-col gap-6 py-5">
      <p className="text-sm text-fg-muted">
        What the Sourcing Qualifier and the Intent agent found about{" "}
        <Link to={`/accounts/${m.account.id}`} className="text-accent hover:underline">
          {m.account.name}
        </Link>
        .
      </p>
      {agents.isLoading ? <Skeleton className="h-32" /> : null}
      {agents.error ? <ErrorState title="The research didn't load" action={<Button onClick={() => void agents.refetch()}>Try again</Button>} /> : null}
      {nothing ? <EmptyState title="Nothing from the agents yet" description="The research shows here once the Sourcing Qualifier or the Intent agent has looked at this account." /> : null}
      {found && (Object.keys(found.research).length || found.motion) ? <Sourcing found={found} /> : null}
      {found?.signals.length ? (
        <Block title="Intent signals" hint="Last 90 days">
          <Items items={found.signals.map(signalItem)} />
        </Block>
      ) : null}
      {found?.events.length ? (
        <Block title="Events they're at">
          <Items items={found.events.map(eventItem)} />
        </Block>
      ) : null}
      <OlderAccountResearch meeting={m} />
    </div>
  );
}
