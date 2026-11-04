import { Plus, Route, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import type { CallingRule, CallingSettings, CallingSettingsChange } from "@/shared/api/generated/model";
import { Button, Input, Select } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

type Tool = CallingRule["tool"];
const TOOLS: { value: Tool; label: string }[] = [
  { value: "phone", label: "Phone" },
  { value: "aircall", label: "Aircall" },
];

interface Props {
  view: CallingSettings;
  saving: boolean;
  onSave: (change: CallingSettingsChange) => void;
}

/** First match wins, then the default (spec 54.2). Countries are two-letter codes. */
export function CallingRules({ view, saving, onSave }: Props) {
  const [rows, setRows] = useState(view.rules.map((rule) => ({ countries: rule.countries.join(", "), tool: rule.tool })));
  const [fallback, setFallback] = useState<Tool>(view.default_tool);
  useEffect(() => {
    setRows(view.rules.map((rule) => ({ countries: rule.countries.join(", "), tool: rule.tool })));
    setFallback(view.default_tool);
  }, [view]);
  const off = !view.can_edit || saving;
  const save = () =>
    onSave({
      default_tool: fallback,
      rules: rows.filter((row) => row.countries.trim()).map((row) => ({ countries: row.countries.split(/[\s,]+/).filter(Boolean), tool: row.tool })),
    });

  return (
    <SettingsCard title="Which tool calls which country" icon={<Route aria-hidden className="size-4" />} description="From the top: the first rule that matches the number's country wins." tour="calling-rules">
      <div className="flex flex-col gap-2 px-4 py-3">
        {rows.map((row, index) => (
          <div key={index} className="flex flex-wrap items-center gap-2">
            <Input aria-label={`Countries in rule ${index + 1}`} className="h-8 w-48" value={row.countries} disabled={off} placeholder="US, IN" onChange={(event) => setRows(rows.map((item, at) => (at === index ? { ...item, countries: event.target.value } : item)))} />
            <span className="text-sm text-fg-muted">call with</span>
            <Select aria-label={`Tool for rule ${index + 1}`} className="h-8 w-auto" value={row.tool} disabled={off} onChange={(event) => setRows(rows.map((item, at) => (at === index ? { ...item, tool: event.target.value as Tool } : item)))}>
              {TOOLS.map((tool) => (
                <option key={tool.value} value={tool.value}>
                  {tool.label}
                </option>
              ))}
            </Select>
            {view.can_edit ? (
              <Button size="icon" variant="ghost" aria-label={`Remove rule ${index + 1}`} disabled={off} onClick={() => setRows(rows.filter((_, at) => at !== index))}>
                <Trash2 />
              </Button>
            ) : null}
          </div>
        ))}
        {view.can_edit ? (
          <div>
            <Button size="sm" variant="ghost" disabled={off} onClick={() => setRows([...rows, { countries: "", tool: "phone" }])}>
              <Plus /> Add a rule
            </Button>
          </div>
        ) : null}
      </div>
      <SettingRow label="Every other country" description="When no rule matches.">
        <Select aria-label="Tool for every other country" className="h-8 w-auto" value={fallback} disabled={off} onChange={(event) => setFallback(event.target.value as Tool)}>
          {TOOLS.map((tool) => (
            <option key={tool.value} value={tool.value}>
              {tool.label}
            </option>
          ))}
        </Select>
      </SettingRow>
      {view.can_edit ? (
        <div className="flex justify-end border-t border-line-subtle px-4 py-3">
          <Button size="sm" variant="primary" disabled={off} onClick={save}>
            Save rules
          </Button>
        </div>
      ) : null}
    </SettingsCard>
  );
}
