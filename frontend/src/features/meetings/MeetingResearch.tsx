import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Radar, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import type { MeetingDetail } from "@/shared/api/generated/model";
import { researchGaps } from "@/shared/api/legacyMeetings";
import { humanize } from "@/shared/lib/format";
import { Button, EmptyState, Tag } from "@/shared/ui";
import { Block } from "./BriefSections";
import { angle, background, battlecards, competitors, hunterPeople, intent, milestones, news, websiteAnalysis, whyNow, type Item } from "./research";
import type { MeetingAi } from "./useMeetingAi";

function Items({ items }: { items: Item[] }) {
  return (
    <ul className="divide-y divide-line-subtle rounded-lg border border-line">
      {items.map((item, index) => (
        <li key={`${item.title}-${index}`} className="px-3 py-2 text-sm">
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              {item.url ? (
                <a href={item.url} target="_blank" rel="noreferrer" className="font-medium text-fg hover:underline">
                  {item.title || item.snippet}
                </a>
              ) : (
                <span className="font-medium text-fg">{item.title || item.snippet}</span>
              )}
              {item.title && item.snippet ? <p className="line-clamp-2 text-fg-muted">{item.snippet}</p> : null}
            </div>
            {item.meta ? <span className="shrink-0 text-xs text-fg-subtle">{item.meta}</span> : null}
            {item.url ? <ExternalLink aria-hidden className="mt-0.5 size-3 shrink-0 text-fg-subtle" /> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

function Bullets({ lines }: { lines: string[] }) {
  return (
    <ul className="ml-4 list-disc space-y-1 text-sm text-fg">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

interface Props {
  meeting: MeetingDetail;
  ai: MeetingAi;
  canIntel: boolean;
}

/** What we know about the account, from the web-intel run and the account's own research, each with its source. */
export function MeetingResearch({ meeting: m, ai, canIntel }: Props) {
  const gaps = useQuery({ queryKey: ["meeting-research-gaps", m.id], queryFn: () => researchGaps(m.id), enabled: canIntel && Boolean(m.account), staleTime: 60_000 });
  const gapList = Array.isArray(gaps.data) ? gaps.data : (gaps.data?.gaps ?? []);
  const r = m.research;
  const a = m.account_research;
  const way = angle(r, a);
  const signals = whyNow(r);
  const buying = intent(r, a);
  const headlines = news(r, a);
  const marks = milestones(r);
  const rivals = competitors(r, a);
  const cards = battlecards(r);
  const people = hunterPeople(a, r);
  const about = background(r);
  const site = websiteAnalysis(r);
  const nothing = !way && !signals.length && !buying && !headlines.length && !rivals.length && !cards.length && !people.length && !about && !site.length;
  // tl;dv keeps the recording's insights in the same place web intel writes, so running intel here would erase them.
  const recorded = Boolean(m.recording);

  const runs = canIntel && m.account && !recorded ? (
    <>
      {gapList.length ? (
        <Button size="sm" variant="ghost" loading={ai.more.isPending} onClick={() => ai.more.mutate()}>
          Fill {gapList.length} research {gapList.length === 1 ? "gap" : "gaps"}
        </Button>
      ) : null}
      <Button size="sm" loading={ai.intel.isPending} onClick={() => ai.intel.mutate()}>
        <Radar /> {m.prep.intel ? "Re-run web intel" : "Run web intel"}
      </Button>
    </>
  ) : null;

  if (!m.account) {
    return <EmptyState title="No account linked" description="Link the account to see its research and run web intel." />;
  }
  return (
    <div className="flex flex-col gap-6 py-5">
      <div className="flex flex-wrap items-center gap-2">
        <p className="flex-1 text-sm text-fg-muted">
          Research on{" "}
          <Link to={`/accounts/${m.account.id}`} className="text-accent hover:underline">
            {m.account.name}
          </Link>
          : web intel covers the website, news, Hunter, signals, competitors and the people coming.
        </p>
        {runs}
      </div>
      {nothing ? (
        <EmptyState
          title="No research yet"
          description={canIntel ? "Run web intel for a briefing, the buying group, why-now signals, news and competitors: about a minute." : "An AE can run web intel for this meeting."}
          action={
            canIntel && !recorded ? (
              <Button variant="primary" loading={ai.intel.isPending} onClick={() => ai.intel.mutate()}>
                <Sparkles /> Run web intel
              </Button>
            ) : null
          }
        />
      ) : null}
      {way ? (
        <Block title="The way in" hint="From the ICP research">
          <div className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
            {way.starter ? <p className="text-fg italic">“{way.starter}”</p> : null}
            {way.angle ? (
              <p>
                <span className="font-medium">Beacon angle:</span> {way.angle}
              </p>
            ) : null}
            {way.whyNow ? (
              <p>
                <span className="font-medium">Why now:</span> {way.whyNow}
              </p>
            ) : null}
            {way.pains.length ? (
              <div>
                <p className="font-medium">Their pains</p>
                <Bullets lines={way.pains} />
              </div>
            ) : null}
            {way.talkingPoints.length ? (
              <div>
                <p className="font-medium">Talking points</p>
                <Bullets lines={way.talkingPoints} />
              </div>
            ) : null}
          </div>
        </Block>
      ) : null}
      {signals.length || buying ? (
        <Block title="Why now">
          {buying?.hiring.length ? (
            <div className="flex flex-wrap items-center gap-1.5 text-sm">
              <span className="text-fg-muted">Hiring:</span>
              {buying.hiring.map((role) => (
                <Tag key={role} color="green">
                  {role}
                </Tag>
              ))}
            </div>
          ) : null}
          {buying?.funding ? <p className="text-sm text-fg">Funding: {buying.funding}</p> : null}
          {signals.length ? <Items items={signals} /> : null}
        </Block>
      ) : null}
      {headlines.length || marks.length ? (
        <Block title="News and milestones">
          <Items items={[...headlines, ...marks]} />
        </Block>
      ) : null}
      {rivals.length || cards.length ? (
        <Block title="Competition" hint="The biggest one is usually building it in-house">
          {rivals.length ? <Items items={rivals} /> : null}
          {cards.length ? <Items items={cards.map((card) => ({ ...card, meta: card.meta ? humanize(card.meta) : "Battlecard" }))} /> : null}
        </Block>
      ) : null}
      {people.length ? (
        <Block title="Other people we found" hint="Hunter">
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {people.map((person) => (
              <li key={`${person.name}-${person.email}`} className="flex items-center gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-medium text-fg">{person.name}</span>
                  {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                </span>
                {person.email ? <span className="truncate text-xs text-fg-subtle">{person.email}</span> : null}
              </li>
            ))}
          </ul>
        </Block>
      ) : null}
      {about || site.length ? (
        <Block title="About them">
          {about ? (
            <p className="text-sm text-fg">
              {about.summary}
              {about.founded ? ` Founded ${about.founded}.` : ""}{" "}
              {about.url ? (
                <a href={about.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  Source
                </a>
              ) : null}
            </p>
          ) : null}
          {site.length ? (
            <details className="rounded-lg border border-line px-3 py-2 text-sm">
              <summary className="cursor-pointer font-medium text-fg">What their website says</summary>
              <dl className="mt-2 grid gap-1.5">
                {site.map(([key, value]) => (
                  <div key={key}>
                    <dt className="text-xs font-medium text-fg-muted">{humanize(key)}</dt>
                    <dd className="text-fg">{value}</dd>
                  </div>
                ))}
              </dl>
            </details>
          ) : null}
        </Block>
      ) : null}
    </div>
  );
}
