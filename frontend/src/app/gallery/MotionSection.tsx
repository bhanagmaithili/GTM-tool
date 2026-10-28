import { Bell, Inbox, RotateCcw } from "lucide-react";
import { useState } from "react";

import { Beacon, Button, Card, CardBody, CountUp, Person, Stagger, Tag } from "@/shared/ui";
import { PROSPECTS } from "./fixtures";
import { Row, Section, Stage } from "./parts";

const TIMING = [
  ["instant · 80ms", "a press"],
  ["fast · 120ms", "hover, tooltips, leaving"],
  ["base · 180ms", "menus, popovers, tabs, pills"],
  ["slow · 240ms", "dialogs, sheets, list entry"],
];

const KPIS = [
  { label: "Calls this week", value: 148 },
  { label: "Meetings booked", value: 12 },
  { label: "Pipeline added", value: 486000, money: true },
  { label: "Reply rate", value: 18.5, percent: true },
];

const money = (value: number) => `$${Math.round(value / 1000)}k`;

export function MotionSection() {
  const [run, setRun] = useState(0);
  return (
    <Section
      id="motion"
      title="Motion"
      description="Short and calm: ease-out to arrive, ease-in to leave, transform and opacity only. Turn on Reduced motion in the header to see every move become a fade or nothing."
    >
      <Row label="Timing" hint="tokens in theme.css">
        <dl className="grid w-full max-w-lg grid-cols-[8rem_1fr] gap-x-4 gap-y-1 text-sm">
          {TIMING.map(([token, use]) => (
            <div key={token} className="contents">
              <dt className="font-medium text-fg tabular-nums">{token}</dt>
              <dd className="text-fg-muted">{use}</dd>
            </div>
          ))}
        </dl>
      </Row>
      <Row label="Replay" hint="first paint only">
        <Button size="sm" onClick={() => setRun((count) => count + 1)}>
          <RotateCcw /> Replay count-up and list entry
        </Button>
      </Row>
      <Row label="Count-up" hint="once, on first paint" className="items-stretch">
        <div key={run} className="grid w-full grid-cols-2 gap-2 sm:grid-cols-4">
          {KPIS.map((kpi) => (
            <div key={kpi.label} className="min-w-0 rounded-lg border border-line px-3 py-2">
              <div className="truncate text-xs text-fg-muted">{kpi.label}</div>
              <CountUp
                value={kpi.value}
                format={kpi.money ? money : kpi.percent ? (value) => `${value.toFixed(1)}%` : undefined}
                className="text-lg font-semibold tracking-tight text-fg"
              />
            </div>
          ))}
        </div>
      </Row>
      <Row label="List entry" hint="a 24ms stagger, never on refetch">
        <Stage className="max-w-md">
          <Stagger as="ul" key={run} className="divide-y divide-line-subtle">
            {PROSPECTS.slice(0, 6).map((prospect) => (
              <li key={prospect.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <Person name={prospect.name} />
                <span className="ml-auto truncate text-xs text-fg-muted">{prospect.company}</span>
              </li>
            ))}
          </Stagger>
        </Stage>
      </Row>
      <Row label="Beacon" hint="the signature, for live things only">
        <span className="inline-flex items-center gap-2 text-sm text-fg">
          <Beacon /> Lead waiting
        </span>
        <span className="inline-flex items-center gap-2 text-sm text-fg">
          <Beacon tone="accent" /> Syncing mailbox
        </span>
        <span className="inline-flex items-center gap-2 text-sm text-fg">
          <Beacon tone="warning" /> Pickup window closing
        </span>
        <span className="inline-flex items-center gap-2 text-sm text-fg">
          <Beacon tone="danger" /> Recording
        </span>
      </Row>
      <Row label="Beacon in place" className="items-stretch">
        <div className="flex w-full flex-col gap-3">
          <div className="flex items-center gap-2.5 rounded-lg border border-brand/40 bg-brand-soft px-3 py-2 text-sm text-fg">
            <Beacon />
            <span className="flex-1">3 new leads are waiting in the inbox.</span>
            <span className="font-medium">Review</span>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Button key={run} variant="ghost" size="icon" aria-label="4 in your inbox" className="relative">
              <Bell />
              <span className="absolute top-0.5 right-0.5 grid h-3.5 min-w-3.5 place-items-center rounded-full bg-danger px-0.5 text-[9px] font-semibold text-ink-fg motion-beacon [--ui-beacon-color:var(--ui-danger)] [--ui-beacon-count:2] [--ui-beacon-scale:2]">
                4
              </span>
            </Button>
            <span className="text-xs text-fg-muted">An unread count pulses twice when it changes, then rests.</span>
          </div>
          <Card className="max-w-md">
            <CardBody className="flex items-center gap-2 text-sm">
              <Inbox aria-hidden className="size-4 text-fg-muted" />
              <span className="font-medium">Northwind</span>
              <Tag color="green">Webinar</Tag>
              <span className="ml-auto inline-flex items-center gap-1.5 text-xs font-medium text-fg-muted">
                <Beacon className="size-1.5" /> Pick up within 5h
              </span>
            </CardBody>
          </Card>
        </div>
      </Row>
    </Section>
  );
}
