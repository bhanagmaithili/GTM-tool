import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { Loader2, Tags, X } from "lucide-react";
import { useAuth } from "../lib/AuthContext";
import { useToast } from "../lib/ToastContext";
import { marketingEventMoveApi, type EventMoveOptions, type EventMoveResult } from "../lib/api/marketing";

// Marketing Inbound — marketing-sourced accounts and prospects, kept out of
// Account Sourcing and Prospecting and worked end to end here. The Accounts and
// Prospects views are the regular Account Sourcing / Prospecting screens; while
// the URL is under /marketing-inbound the API layer scopes every list, summary,
// export and bulk call to marketing leads (see withLeadOrigin in lib/api/core.ts).
const TABS = [
  { to: "accounts", label: "Accounts" },
  { to: "prospects", label: "Prospects" },
  { to: "overall", label: "Overall Performance" },
];

const LINE = "#e3e9f2";
const INK = "#1d2b3c";
const SUB = "#5f7390";

// Admin tool: move records already tagged to an event into Marketing Inbound.
function EventMoveModal({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const toast = useToast();
  const [options, setOptions] = useState<EventMoveOptions | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [preview, setPreview] = useState<EventMoveResult | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => marketingEventMoveApi.options().then(setOptions).catch(() => setOptions({ events: [], moved_accounts: 0, moved_prospects: 0 }));
  useEffect(() => { void load(); }, []);

  const toggle = (event: string) => {
    setPreview(null);
    setPicked((cur) => (cur.includes(event) ? cur.filter((e) => e !== event) : [...cur, event]));
  };

  const runPreview = async () => {
    setBusy(true);
    try { setPreview(await marketingEventMoveApi.move(picked, true)); }
    catch (e) { toast.error(e instanceof Error ? e.message : "Preview failed", "Preview failed"); }
    finally { setBusy(false); }
  };

  const runMove = async () => {
    setBusy(true);
    try {
      const res = await marketingEventMoveApi.move(picked, false);
      toast.success(`Moved ${res.accounts} account${res.accounts === 1 ? "" : "s"} and ${res.prospects} prospect${res.prospects === 1 ? "" : "s"} to Marketing Inbound.`, "Moved");
      setPicked([]); setPreview(null);
      await load();
      onChanged();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Move failed", "Move failed"); }
    finally { setBusy(false); }
  };

  const runUndo = async () => {
    if (!window.confirm("Move every record that was moved from event tags back to Prospecting and Account Sourcing?")) return;
    setBusy(true);
    try {
      const res = await marketingEventMoveApi.undo();
      toast.success(`Moved ${res.accounts} account${res.accounts === 1 ? "" : "s"} and ${res.prospects} prospect${res.prospects === 1 ? "" : "s"} back.`, "Moved back");
      await load();
      onChanged();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Move back failed", "Move back failed"); }
    finally { setBusy(false); }
  };

  return (
    <div role="dialog" aria-modal="true" onClick={() => { if (!busy) onClose(); }} style={{ position: "fixed", inset: 0, zIndex: 130, background: "rgba(15,26,42,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: "min(560px, 100%)", maxHeight: "86vh", overflow: "auto", background: "#fff", borderRadius: 16, padding: "22px 24px", boxShadow: "0 24px 60px rgba(15,23,42,0.25)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <div style={{ fontSize: 17, fontWeight: 800, color: INK }}>Import from event tags</div>
            <div style={{ marginTop: 6, fontSize: 13, color: SUB, lineHeight: 1.5 }}>
              Pick the events that count as marketing. Their tagged accounts (with all their prospects) and tagged prospects move into Marketing Inbound and leave Prospecting and Account Sourcing. Assignment, status, notes and history stay as they are. You can move them back.
            </div>
          </div>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" style={{ border: `1px solid ${LINE}`, background: "#fff", borderRadius: 10, width: 32, height: 32, cursor: "pointer", display: "grid", placeItems: "center", color: SUB, flexShrink: 0 }}><X size={15} /></button>
        </div>

        <div style={{ marginTop: 14, display: "grid", gap: 6 }}>
          {!options ? (
            <div style={{ color: SUB, display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}><Loader2 size={15} className="animate-spin" /> Loading events…</div>
          ) : options.events.length === 0 ? (
            <div style={{ color: SUB, fontSize: 13 }}>No event tags to import. Tag accounts or prospects to an event first.</div>
          ) : (
            options.events.map((o) => (
              <label key={o.event} style={{ display: "flex", alignItems: "center", gap: 10, border: `1px solid ${picked.includes(o.event) ? "#cfe89a" : LINE}`, background: picked.includes(o.event) ? "#f6fbea" : "#fff", borderRadius: 10, padding: "9px 12px", cursor: "pointer" }}>
                <input type="checkbox" checked={picked.includes(o.event)} onChange={() => toggle(o.event)} style={{ width: 15, height: 15, margin: 0, accentColor: "#6fae27" }} />
                <span style={{ flex: 1, fontSize: 13.5, fontWeight: 700, color: INK }}>{o.event}</span>
                <span style={{ fontSize: 12, color: SUB, whiteSpace: "nowrap" }}>{o.accounts} account{o.accounts === 1 ? "" : "s"} · {o.prospects} tagged prospect{o.prospects === 1 ? "" : "s"}</span>
              </label>
            ))
          )}
        </div>

        {preview && (
          <div style={{ marginTop: 14, borderRadius: 12, border: "1px solid #d5dfec", background: "#f6f8fc", padding: "12px 14px", fontSize: 13, color: INK, lineHeight: 1.6 }}>
            This will move <strong>{preview.accounts} account{preview.accounts === 1 ? "" : "s"}</strong> and <strong>{preview.prospects} prospect{preview.prospects === 1 ? "" : "s"}</strong> (including every prospect of those accounts).
            {preview.accounts_with_deals > 0 ? <> {preview.accounts_with_deals} of the accounts already {preview.accounts_with_deals === 1 ? "has" : "have"} a deal in Pipeline; the deal{preview.accounts_with_deals === 1 ? "" : "s"} stay{preview.accounts_with_deals === 1 ? "s" : ""} where {preview.accounts_with_deals === 1 ? "it is" : "they are"}.</> : null}
          </div>
        )}

        <div style={{ marginTop: 16, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div>
            {options && (options.moved_accounts > 0 || options.moved_prospects > 0) ? (
              <button type="button" className="crm-button soft" disabled={busy} onClick={() => void runUndo()}>
                Move all {options.moved_accounts} account{options.moved_accounts === 1 ? "" : "s"} / {options.moved_prospects} prospect{options.moved_prospects === 1 ? "" : "s"} back
              </button>
            ) : null}
          </div>
          <div style={{ display: "flex", gap: 10 }}>
            <button type="button" className="crm-button soft" disabled={busy || picked.length === 0} onClick={() => void runPreview()}>Preview</button>
            <button type="button" className="crm-button primary" disabled={busy || !preview || (preview.accounts === 0 && preview.prospects === 0)} onClick={() => void runMove()}>
              {busy ? "Working…" : "Move to Marketing Inbound"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function MarketingInbound() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const [showMove, setShowMove] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  return (
    // minmax(0, 1fr): without it the single grid column grows to fit the widest
    // child (the prospects table) and pushes the whole page past the viewport.
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 12, minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <div
          role="tablist"
          aria-label="Marketing Inbound views"
          style={{ display: "inline-flex", gap: 4, background: "#fff", border: `1px solid ${LINE}`, borderRadius: 12, padding: 4, width: "fit-content" }}
        >
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              role="tab"
              style={({ isActive }) => ({
                padding: "7px 18px",
                borderRadius: 9,
                fontSize: 13.5,
                fontWeight: 800,
                textDecoration: "none",
                background: isActive ? "#f3fbe3" : "transparent",
                color: isActive ? "#4d7c0f" : SUB,
              })}
            >
              {tab.label}
            </NavLink>
          ))}
        </div>
        {isAdmin ? (
          <button type="button" className="crm-button soft" onClick={() => setShowMove(true)} title="Move accounts and prospects already tagged to an event into Marketing Inbound">
            <Tags size={14} /> Import from event tags
          </button>
        ) : null}
      </div>
      {/* key remounts the active view after a move so its list reloads */}
      <div style={{ minWidth: 0 }}>
        <Outlet key={refreshKey} />
      </div>
      {showMove ? (
        <EventMoveModal
          onClose={() => setShowMove(false)}
          onChanged={() => { setRefreshKey((k) => k + 1); navigate(".", { replace: true }); }}
        />
      ) : null}
    </div>
  );
}
