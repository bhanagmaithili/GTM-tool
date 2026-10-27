import EventSelect from "./EventListEditor";
import ChannelItemSelect from "./ChannelItemSelect";
import { ChannelListEditButton } from "./ChannelListEditor";
import { serializeMarketingSource } from "../lib/dealSources";
import { useChannelOptions } from "../lib/useChannelOptions";

// Marketing Inbound "Channel": the same channel list as a deal's Marketing lead
// source (Google Ads … Other, Events). Choosing Events shows the shared,
// editable event list; Other asks for a short description. Stored as
// "google_ads", "events:<event>" or "other:<text>".

function fromStored(value: string, known: Set<string>): { base: string; custom: string } {
  const text = (value || "").trim();
  if (!text) return { base: "", custom: "" };
  const sep = text.indexOf(":");
  if (sep > 0) {
    const base = text.slice(0, sep);
    if (base === "events" || base === "other" || known.has(base)) return { base, custom: text.slice(sep + 1) };
  }
  if (known.has(text)) return { base: text, custom: "" };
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
  const { options } = useChannelOptions();
  const { base, custom } = fromStored(value, new Set(options.map((o) => o.value)));
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <select
          value={base}
          onChange={(e) => onChange(e.target.value ? serializeMarketingSource(e.target.value, "") : "")}
          style={{ flex: 1, minWidth: 0, ...style }}
        >
          <option value="">Select a channel</option>
          {options.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
        <ChannelListEditButton />
      </div>
      {base === "events" && (
        <EventSelect
          value={custom}
          onChange={(name) => onChange(serializeMarketingSource("events", name))}
          placeholder="Select an event"
          style={style}
        />
      )}
      {base && base !== "events" && base !== "other" && (
        <ChannelItemSelect
          channelKey={base}
          value={custom}
          onChange={(item) => onChange(serializeMarketingSource(base, item))}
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
