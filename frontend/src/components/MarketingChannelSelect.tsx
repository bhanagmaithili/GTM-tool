import EventSelect from "./EventListEditor";
import { MARKETING_LEAD_SOURCES, serializeMarketingSource } from "../lib/dealSources";

// Marketing Inbound "Channel": the same channel list as a deal's Marketing lead
// source (Google Ads … Other, Events). Choosing Events shows the shared,
// editable event list; Other asks for a short description. Stored as
// "google_ads", "events:<event>" or "other:<text>".

const KNOWN = new Set(MARKETING_LEAD_SOURCES.map((s) => s.value as string));

function fromStored(value: string): { base: string; custom: string } {
  const text = (value || "").trim();
  if (!text) return { base: "", custom: "" };
  const sep = text.indexOf(":");
  if (sep > 0) {
    const base = text.slice(0, sep);
    if (base === "events" || base === "other") return { base, custom: text.slice(sep + 1) };
  }
  if (KNOWN.has(text)) return { base: text, custom: "" };
  // Older free-text channels: keep them as an "Other" description.
  if (text.toLowerCase() === "events") return { base: "events", custom: "" };
  return { base: "other", custom: text };
}

export default function MarketingChannelSelect({
  value,
  onChange,
  style,
}: {
  value: string;
  onChange: (value: string) => void;
  style?: React.CSSProperties;
}) {
  const { base, custom } = fromStored(value);
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <select
        value={base}
        onChange={(e) => onChange(e.target.value ? serializeMarketingSource(e.target.value, "") : "")}
        style={{ width: "100%", ...style }}
      >
        <option value="">Select a channel</option>
        {MARKETING_LEAD_SOURCES.map((s) => (
          <option key={s.value} value={s.value}>{s.label}</option>
        ))}
      </select>
      {base === "events" && (
        <EventSelect
          value={custom}
          onChange={(name) => onChange(serializeMarketingSource("events", name))}
          placeholder="Select an event"
          style={style}
        />
      )}
      {base === "other" && (
        <input
          value={custom}
          onChange={(e) => onChange(serializeMarketingSource("other", e.target.value))}
          placeholder="Describe the channel"
          style={{ width: "100%", boxSizing: "border-box", ...style }}
        />
      )}
    </div>
  );
}
