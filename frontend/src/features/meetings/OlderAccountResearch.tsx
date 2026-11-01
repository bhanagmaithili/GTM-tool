import type { MeetingDetail } from "@/shared/api/generated/model";
import { humanize } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { Block } from "./BriefSections";
import { Older } from "./OlderResearch";
import { angle, background, battlecards, competitors, intent, milestones, news, websiteAnalysis, whyNow } from "./research";
import { Bullets, Items } from "./ResearchItems";

/** What the old web-intel runs and enrichment cache hold on the account, to read but not to rely on. */
export function OlderAccountResearch({ meeting: m }: { meeting: MeetingDetail }) {
  const r = m.research;
  const a = m.account_research;
  const way = angle(r, a);
  const signals = whyNow(r);
  const buying = intent(r, a);
  const headlines = news(r, a);
  const marks = milestones(r);
  const rivals = competitors(r, a);
  const cards = battlecards(r);
  const about = background(r);
  const site = websiteAnalysis(r);
  if (!way && !signals.length && !buying && !headlines.length && !marks.length && !rivals.length && !cards.length && !about && !site.length) return null;
  return (
    <Older>
      {way ? (
        <Block title="The way in">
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
        <Block title="Competition">
          {rivals.length ? <Items items={rivals} /> : null}
          {cards.length ? <Items items={cards.map((card) => ({ ...card, meta: card.meta ? humanize(card.meta) : "Battlecard" }))} /> : null}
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
    </Older>
  );
}
