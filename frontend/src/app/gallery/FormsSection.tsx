import { useState } from "react";

import { Field, InlineEdit, Input, SearchInput, Segmented, Select, Switch, Textarea } from "@/shared/ui";
import { Row, Section } from "./parts";

const later = <T,>(value: T) => new Promise<T>((resolve) => window.setTimeout(() => resolve(value), 700));

const STAGE_OPTIONS = [
  { value: "discovery", label: "Discovery" },
  { value: "demo", label: "Demo scheduled" },
  { value: "proposal", label: "Proposal" },
];

export function FormsSection() {
  const [query, setQuery] = useState("Acme");
  const [on, setOn] = useState(true);
  const [view, setView] = useState<"table" | "board">("table");
  const [range, setRange] = useState("30");
  const [industry, setIndustry] = useState<string | null>("Software");
  const [stage, setStage] = useState<string | null>("demo");
  const [note, setNote] = useState<string | null>("Champion is the VP of Sales Ops.\nWants a pilot in Q1.");
  return (
    <Section id="forms" title="Forms and controls" description="16px text on phones keeps iOS from zooming into a focused field; 13px from the small breakpoint up.">
      <Row label="Input">
        <Input placeholder="Company name" className="max-w-56" />
        <Input defaultValue="beacon.li" className="max-w-56" />
        <Input placeholder="Disabled" disabled className="max-w-56" />
      </Row>
      <Row label="Field" hint="label · hint · error">
        <div className="grid w-full max-w-xl gap-4 sm:grid-cols-2">
          <Field label="Work email" hint="We never email them from here.">
            <Input placeholder="name@company.com" />
          </Field>
          <Field label="Deal value" error="Enter a number, like 24000.">
            <Input defaultValue="24k" />
          </Field>
        </div>
      </Row>
      <Row label="Select and textarea">
        <Select aria-label="Stage" defaultValue="demo" className="w-auto">
          <option value="discovery">Discovery</option>
          <option value="demo">Demo scheduled</option>
          <option value="proposal">Proposal</option>
        </Select>
        <Textarea aria-label="Notes" placeholder="What happened on the call?" className="max-w-md" />
      </Row>
      <Row label="Search" hint="Esc clears">
        <SearchInput value={query} onChange={setQuery} placeholder="Search prospects" aria-label="Search prospects" className="w-64" />
      </Row>
      <Row label="Switch">
        <Switch checked={on} onChange={setOn} label="Email digest" />
        <Switch checked={!on} onChange={(next) => setOn(!next)} label="Opposite" />
        <Switch checked disabled onChange={() => undefined} label="Disabled on" />
        <Switch checked={false} disabled onChange={() => undefined} label="Disabled off" />
      </Row>
      <Row label="Segmented" hint="the active pill slides">
        <Segmented
          label="View"
          options={[
            { value: "table", label: "Table" },
            { value: "board", label: "Board" },
          ]}
          value={view}
          onChange={setView}
        />
        <Segmented
          label="Range"
          options={[
            { value: "7", label: "7 days" },
            { value: "30", label: "30 days" },
            { value: "90", label: "This quarter" },
            { value: "365", label: "Year" },
          ]}
          value={range}
          onChange={setRange}
        />
        <Segmented label="Disabled" options={[{ value: "a", label: "Mine" }, { value: "b", label: "All" }]} value="a" onChange={() => undefined} disabled />
      </Row>
      <Row label="Inline edit" hint="click to edit · saves after 0.7s">
        <dl className="grid w-full max-w-md gap-1">
          <InlineEdit label="Industry" value={industry} onSave={(next) => later(next).then(setIndustry)} />
          <InlineEdit
            label="Stage"
            kind="select"
            value={stage}
            options={STAGE_OPTIONS}
            display={STAGE_OPTIONS.find((option) => option.value === stage)?.label}
            onSave={(next) => later(next).then(setStage)}
          />
          <InlineEdit label="Notes" kind="textarea" value={note} onSave={(next) => later(next).then(setNote)} />
          <InlineEdit label="Website" value={null} onSave={() => later(null)} />
          <InlineEdit label="Owner" value="Read-only value" readOnly onSave={() => later(null)} />
        </dl>
      </Row>
    </Section>
  );
}
