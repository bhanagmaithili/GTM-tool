import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Loader2, X } from "lucide-react";
import EventChips from "../components/EventChips";
import { marketingApi, type MarketingFunnel, type MarketingFunnelAccount, type MarketingFunnelStep, type MarketingOverall, type MarketingOverallDeal } from "../lib/api";

// Marketing Inbound → Funnel. Cohort funnel over the accounts marketing added in
// the chosen window: MQLs added → assigned → demo scheduled → demo done → won.
// Demo steps follow the account's deal milestones, same as Sales Analytics.

const RANGES = [
  { days: 7, label: "1W" },
  { days: 30, label: "1M" },
  { days: 90, label: "3M" },
  { days: 0, label: "All" },
];

const INK = "#1d2b3c";
const SUB = "#5f7390";
const FAINT = "#8a9bb0";
const LINE = "#e3e9f2";
const GREEN = "#6fae27";

const card: React.CSSProperties = { background: "#fff", border: `1px solid ${LINE}`, borderRadius: 14, padding: "16px 18px" };
const th: React.CSSProperties = { textAlign: "left", padding: "8px 10px", fontSize: 11, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: FAINT, borderBottom: `1px solid ${LINE}`, whiteSpace: "nowrap" };
const td: React.CSSProperties = { padding: "9px 10px", fontSize: 13, color: INK, borderBottom: `1px solid #f0f3f8` };
const fmtDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

type Drill = { title: string; step: MarketingFunnelStep["key"]; channel?: string };

// Tile palette mirrors the Sales Analytics Overall Performance cards.
const TILE_TONES: Record<string, { bg: string; text: string }> = {
  mql_added: { bg: "#f3eaff", text: "#7c3aed" },
  demo_scheduled: { bg: "#f1f6ff", text: "#3856c8" },
  demo_done: { bg: "#f1f6ff", text: "#3856c8" },
  qualified_lead: { bg: "#f1f6ff", text: "#3856c8" },
  poc_agreed: { bg: "#f1f6ff", text: "#3856c8" },
  poc_wip: { bg: "#f1f6ff", text: "#3856c8" },
  poc_done: { bg: "#eefbf2", text: "#1e8a5e" },
  commercial_negotiation: { bg: "#fff8ec", text: "#c07a1a" },
  workshop_msa: { bg: "#fff8ec", text: "#c07a1a" },
  closed_won: { bg: "#f1f6ff", text: "#3856c8" },
};
const money = (n: number) => `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;

function csvCell(v: string | number | null | undefined) {
  const s = v == null ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
function downloadDealsCsv(name: string, rows: MarketingOverallDeal[]) {
  const header = ["Deal", "Account", "AE", "SDR", "Reached On", "Date of Meeting", "Meeting Booked With", "Value", "Event"];
  const body = rows.map((r) => [r.deal_name, r.account, r.ae_name, r.sdr_name, r.reached_on, r.meeting_date, r.meeting_booked_with, r.value, r.events.join("; ")]);
  const blob = new Blob([[header, ...body].map((row) => row.map(csvCell).join(",")).join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function MarketingFunnelView() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<MarketingFunnel | null>(null);
  const [error, setError] = useState("");
  const [drill, setDrill] = useState<Drill | null>(null);
  const [drillRows, setDrillRows] = useState<MarketingFunnelAccount[] | null>(null);
  const [perf, setPerf] = useState<MarketingOverall | null>(null);
  const [dealDrill, setDealDrill] = useState<{ key: string; label: string } | null>(null);
  const [dealRows, setDealRows] = useState<MarketingOverallDeal[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    setPerf(null);
    marketingApi.overall(days).then((res) => { if (!cancelled) setPerf(res); }).catch(() => { if (!cancelled) setPerf(null); });
    return () => { cancelled = true; };
  }, [days]);

  useEffect(() => {
    if (!dealDrill) return;
    let cancelled = false;
    setDealRows(null);
    marketingApi.overallDeals(dealDrill.key, days).then((rows) => { if (!cancelled) setDealRows(rows); }).catch(() => { if (!cancelled) setDealRows([]); });
    return () => { cancelled = true; };
  }, [dealDrill, days]);

  // Channel / event breakdown + the waiting-for-a-demo list.
  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError("");
    marketingApi.funnel(days).then((res) => { if (!cancelled) setData(res); }).catch((e) => { if (!cancelled) setError(e instanceof Error ? e.message : "Could not load the breakdown"); });
    return () => { cancelled = true; };
  }, [days]);

  useEffect(() => {
    if (!drill) return;
    let cancelled = false;
    setDrillRows(null);
    marketingApi.funnelAccounts(drill.step, days, drill.channel).then((rows) => { if (!cancelled) setDrillRows(rows); }).catch(() => { if (!cancelled) setDrillRows([]); });
    return () => { cancelled = true; };
  }, [drill, days]);

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontSize: 16, fontWeight: 800, color: INK }}>Report</div>
          <div style={{ fontSize: 12.5, color: SUB, marginTop: 2 }}>
            Marketing leads and deals {days === 0 ? "to date" : `in the last ${days} days`}.
          </div>
        </div>
        <div style={{ display: "inline-flex", gap: 4, background: "#fff", border: `1px solid ${LINE}`, borderRadius: 10, padding: 3 }}>
          {RANGES.map((r) => (
            <button
              key={r.label}
              type="button"
              onClick={() => setDays(r.days)}
              style={{ border: 0, borderRadius: 8, padding: "6px 14px", fontSize: 13, fontWeight: 800, cursor: "pointer", background: days === r.days ? "#f3fbe3" : "transparent", color: days === r.days ? "#4d7c0f" : SUB }}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <div style={card}>
        <div style={{ fontSize: 12.5, color: SUB, marginBottom: 12 }}>
          MQLs Added counts the accounts marketing added in the range. The stage tiles count deals that came through marketing (an event or MQL, or a Marketing Inbound account), like Sales Analytics: a deal counts the first time it reaches each stage in the range.
        </div>
        {!perf ? (
          <div style={{ display: "flex", alignItems: "center", gap: 8, color: SUB, fontSize: 13 }}><Loader2 size={15} className="animate-spin" /> Loading…</div>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 10 }}>
            {perf.tiles.map((tile) => {
              const tone = TILE_TONES[tile.key] ?? TILE_TONES.demo_scheduled;
              return (
                <button
                  key={tile.key}
                  type="button"
                  onClick={() => (tile.key === "mql_added" ? setDrill({ title: "MQLs Added", step: "added" }) : setDealDrill({ key: tile.key, label: tile.label }))}
                  title={tile.key === "mql_added" ? "Show the accounts behind this number" : "Show the deals behind this number"}
                  style={{ textAlign: "left", cursor: "pointer", border: `1px solid ${LINE}`, background: tone.bg, borderRadius: 14, padding: "12px 14px", display: "grid", gap: 6 }}
                >
                  <span style={{ fontSize: 11.5, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: tone.text }}>{tile.label}</span>
                  <span style={{ fontSize: 26, fontWeight: 800, color: INK, lineHeight: 1.1 }}>{tile.count}</span>
                </button>
              );
            })}
            <div style={{ textAlign: "left", border: `1px solid ${LINE}`, background: "#f1f6ff", borderRadius: 14, padding: "12px 14px", display: "grid", gap: 6 }}>
              <span style={{ fontSize: 11.5, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: "#3856c8" }}>Won Value</span>
              <span style={{ fontSize: 26, fontWeight: 800, color: INK, lineHeight: 1.1 }}>{money(perf.won_value)}</span>
            </div>
          </div>
        )}
      </div>

      {error ? <div style={{ ...card, color: "#b91c1c", fontSize: 13 }}>{error}</div> : null}
      {!data && !error ? <div style={{ ...card, display: "flex", alignItems: "center", gap: 8, color: SUB }}><Loader2 size={15} className="animate-spin" /> Loading…</div> : null}

      {data ? (
        <>
          <div style={card}>
            <div style={{ fontSize: 12, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: FAINT, marginBottom: 8 }}>By channel / event</div>
            {data.channels.length === 0 ? (
              <div style={{ fontSize: 13, color: SUB }}>No marketing accounts in this range yet.</div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 560 }}>
                  <thead>
                    <tr>
                      <th style={th}>Channel</th>
                      <th style={th}>MQLs</th>
                      <th style={th}>Assigned</th>
                      <th style={th}>Demo scheduled</th>
                      <th style={th}>Demo done</th>
                      <th style={th}>Won</th>
                      <th style={th}>MQL → demo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.channels.map((row) => (
                      <tr key={row.channel_key || row.channel}>
                        <td style={{ ...td, fontWeight: 700 }}>{row.channel}</td>
                        {([["added", row.added], ["assigned", row.assigned], ["demo_scheduled", row.demo_scheduled], ["demo_done", row.demo_done], ["closed_won", row.closed_won]] as const).map(([key, value]) => (
                          <td key={key} style={td}>
                            {value > 0 ? (
                              <button type="button" onClick={() => setDrill({ title: `${row.channel} — ${data.steps.find((st) => st.key === key)?.label ?? key}`, step: key, channel: row.channel_key })} style={{ border: 0, background: "transparent", padding: 0, cursor: "pointer", color: "#175089", fontWeight: 700, fontSize: 13 }}>{value}</button>
                            ) : (
                              <span style={{ color: FAINT }}>0</span>
                            )}
                          </td>
                        ))}
                        <td style={{ ...td, fontWeight: 700 }}>{row.added_to_demo_pct !== null ? `${row.added_to_demo_pct}%` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div style={card}>
            <div style={{ fontSize: 12, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: FAINT, marginBottom: 8 }}>Waiting for a demo — oldest first</div>
            {data.aging.length === 0 ? (
              <div style={{ fontSize: 13, color: SUB }}>Every marketing account in this range has reached a demo, or none has been added yet.</div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 560 }}>
                  <thead>
                    <tr><th style={th}>Account</th><th style={th}>Channel</th><th style={th}>Added</th><th style={th}>Waiting</th><th style={th}>SDR</th><th style={th}>AE</th></tr>
                  </thead>
                  <tbody>
                    {data.aging.map((row) => (
                      <tr key={row.id}>
                        <td style={{ ...td, fontWeight: 700 }}><Link to={`/account-sourcing/${row.id}`} style={{ color: "#175089", textDecoration: "none" }}>{row.name}</Link>{row.shared ? <span title="Also in Account Sourcing" style={{ marginLeft: 6, background: "#eef2ff", color: "#4338ca", border: "1px solid #c7d2fe", borderRadius: 999, padding: "1px 7px", fontSize: 10.5, fontWeight: 800 }}>In Account Sourcing</span> : null}</td>
                        <td style={td}>{row.channel || "—"}</td>
                        <td style={td}>{fmtDate(row.added_at)}</td>
                        <td style={{ ...td, color: row.days_waiting >= 14 ? "#b45309" : INK, fontWeight: 700 }}>{row.days_waiting}d</td>
                        <td style={td}>{row.sdr_name || <span style={{ color: FAINT }}>Unassigned</span>}</td>
                        <td style={td}>{row.ae_name || <span style={{ color: FAINT }}>Unassigned</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      ) : null}

      {dealDrill && (
        <div role="dialog" aria-modal="true" onClick={() => setDealDrill(null)} style={{ position: "fixed", inset: 0, zIndex: 130, background: "rgba(15,26,42,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: "min(860px, 100%)", maxHeight: "82vh", overflow: "hidden", display: "flex", flexDirection: "column", background: "#fff", borderRadius: 16, boxShadow: "0 24px 60px rgba(15,23,42,0.25)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, padding: "16px 20px", borderBottom: `1px solid ${LINE}` }}>
              <div>
                <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: 0.4, textTransform: "uppercase", color: FAINT }}>Marketing deals</div>
                <div style={{ fontSize: 17, fontWeight: 800, color: INK }}>{dealDrill.label} · {dealRows ? `${dealRows.length} deal${dealRows.length === 1 ? "" : "s"}` : "…"}</div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                {dealRows && dealRows.length > 0 ? (
                  <button type="button" className="crm-button soft" onClick={() => downloadDealsCsv(`marketing-${dealDrill.key}-deals`, dealRows)}><Download size={14} /> Export CSV</button>
                ) : null}
                <button type="button" onClick={() => setDealDrill(null)} aria-label="Close" style={{ border: `1px solid ${LINE}`, background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: SUB }}><X size={15} /></button>
              </div>
            </div>
            <div style={{ overflow: "auto", padding: "6px 20px 18px" }}>
              {dealRows === null ? (
                <div style={{ padding: 16, color: SUB, display: "flex", gap: 8, alignItems: "center" }}><Loader2 size={15} className="animate-spin" /> Loading…</div>
              ) : dealRows.length === 0 ? (
                <div style={{ padding: 16, color: SUB, fontSize: 13 }}>No marketing deals reached this stage in the selected range.</div>
              ) : (
                <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 640 }}>
                  <thead><tr><th style={th}>Deal</th><th style={th}>AE</th><th style={th}>SDR</th><th style={th}>Reached on</th><th style={th}>Date of meeting</th><th style={th}>Meeting with</th></tr></thead>
                  <tbody>
                    {dealRows.map((row) => (
                      <tr key={row.deal_id}>
                        <td style={td}>
                          <Link to={`/deals/${row.deal_id}`} style={{ color: "#175089", textDecoration: "none", fontWeight: 700 }}>{row.deal_name || "—"}</Link>
                          {row.events.length > 0 ? <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 4 }}><EventChips events={row.events} max={2} tone="ink" /></div> : null}
                        </td>
                        <td style={td}>{row.ae_name || "—"}</td>
                        <td style={td}>{row.sdr_name || "—"}</td>
                        <td style={td}>{row.reached_on}</td>
                        <td style={td}>{row.meeting_date || "—"}</td>
                        <td style={{ ...td, color: "#7c3aed", fontWeight: 700 }}>{row.meeting_booked_with || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}

      {drill && (
        <div role="dialog" aria-modal="true" onClick={() => setDrill(null)} style={{ position: "fixed", inset: 0, zIndex: 130, background: "rgba(15,26,42,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: "min(640px, 100%)", maxHeight: "82vh", overflow: "hidden", display: "flex", flexDirection: "column", background: "#fff", borderRadius: 16, boxShadow: "0 24px 60px rgba(15,23,42,0.25)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "16px 20px", borderBottom: `1px solid ${LINE}` }}>
              <div style={{ fontSize: 16, fontWeight: 800, color: INK }}>{drill.title}</div>
              <button type="button" onClick={() => setDrill(null)} aria-label="Close" style={{ border: `1px solid ${LINE}`, background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: SUB }}><X size={15} /></button>
            </div>
            <div style={{ overflow: "auto", padding: "6px 20px 18px" }}>
              {drillRows === null ? (
                <div style={{ padding: 16, color: SUB, display: "flex", gap: 8, alignItems: "center" }}><Loader2 size={15} className="animate-spin" /> Loading…</div>
              ) : drillRows.length === 0 ? (
                <div style={{ padding: 16, color: SUB, fontSize: 13 }}>No accounts here.</div>
              ) : (
                <table style={{ width: "100%", borderCollapse: "collapse" }}>
                  <thead><tr><th style={th}>Account</th><th style={th}>Channel</th><th style={th}>Added</th><th style={th}>SDR / AE</th></tr></thead>
                  <tbody>
                    {drillRows.map((row) => (
                      <tr key={row.id}>
                        <td style={{ ...td, fontWeight: 700 }}><Link to={`/account-sourcing/${row.id}`} style={{ color: "#175089", textDecoration: "none" }}>{row.name}</Link>{row.shared ? <span title="Also in Account Sourcing" style={{ marginLeft: 6, background: "#eef2ff", color: "#4338ca", border: "1px solid #c7d2fe", borderRadius: 999, padding: "1px 7px", fontSize: 10.5, fontWeight: 800 }}>In Account Sourcing</span> : null}</td>
                        <td style={td}>{row.channel || "—"}</td>
                        <td style={td}>{fmtDate(row.added_at)}</td>
                        <td style={td}>{[row.sdr_name, row.ae_name].filter(Boolean).join(" / ") || <span style={{ color: FAINT }}>Unassigned</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
