import { memo, useId, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Building2, CalendarDays, ChartColumnBig, CheckSquare, Database, KanbanSquare, Megaphone, MoreHorizontal, Radar, Repeat, Search, Settings, Sparkles, X } from "lucide-react";
import { useDialog } from "../../hooks/useDialog";
import { useAuth } from "../../lib/AuthContext";
import { useMe } from "@/shared/session/me";
import { useZippy } from "../zippy/ZippyContext";

// Four everyday destinations stay one tap away; everything else lives in the
// "More" sheet. Eight tabs used to be squeezed into a 375px bar, pushing Data
// Room and Search off-screen with nothing to show they were there.
const PRIMARY = [
  { to: "/pipeline", label: "Pipeline", icon: KanbanSquare },
  { to: "/prospecting", label: "Prospects", icon: Radar },
  { to: "/meetings", label: "Meetings", icon: CalendarDays },
  { to: "/tasks", label: "Tasks", icon: CheckSquare },
];

// The desktop sidebar is hidden on phones, so this is the only way to these.
const MORE = [
  { to: "/account-sourcing", label: "Account Sourcing", icon: Building2 },
  { to: "/accounts", label: "Accounts (new)", icon: Sparkles, flag: "accounts_v2" },
  { to: "/marketing-inbound", label: "Marketing Inbound", icon: Megaphone },
  { to: "/sequences", label: "Sequences", icon: Repeat },
  { to: "/sales-analytics", label: "Sales Analytics", icon: ChartColumnBig },
  { to: "/data-room", label: "Data Room", icon: Database },
  { to: "/settings", label: "Settings", icon: Settings },
];

const itemStyle = (isActive: boolean): React.CSSProperties => ({
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  gap: 2,
  padding: "4px 6px",
  borderRadius: 10,
  textDecoration: "none",
  minWidth: 56,
  flex: "1 1 0",
  border: "none",
  background: isActive ? "#f3fbe3" : "transparent",
  color: isActive ? "#4d7c0f" : "#7a96b0",
  cursor: "pointer",
  fontFamily: "inherit",
  transition: "color 0.15s, background 0.15s",
});

const sheetRowStyle = (isActive: boolean): React.CSSProperties => ({
  display: "flex",
  alignItems: "center",
  gap: 12,
  width: "100%",
  minHeight: 48,
  padding: "0 14px",
  borderRadius: 12,
  border: "none",
  background: isActive ? "#f3fbe3" : "transparent",
  color: isActive ? "#4d7c0f" : "#1f2d3d",
  fontSize: 15,
  fontWeight: 700,
  textDecoration: "none",
  cursor: "pointer",
  fontFamily: "inherit",
  textAlign: "left",
});

function MoreSheet({ onClose, onSearch }: { onClose: () => void; onSearch?: () => void }) {
  const titleId = useId();
  const dialogRef = useDialog<HTMLDivElement>(onClose);
  const { user } = useAuth();
  const flags = useMe().data?.flags ?? [];
  // Same rules as the desktop sidebar: the marketing role doesn't get Marketing
  // Inbound, and pilot entries show only to users their flag is on for.
  const items = MORE.filter(
    (item) => !(item.to === "/marketing-inbound" && user?.role === "marketing") && (!item.flag || flags.includes(item.flag)),
  );
  return (
    <>
      <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15, 23, 42, 0.35)", zIndex: 210 }} />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        style={{
          position: "fixed",
          left: 0,
          right: 0,
          bottom: 0,
          zIndex: 211,
          background: "#ffffff",
          borderRadius: "18px 18px 0 0",
          padding: "12px 12px calc(12px + env(safe-area-inset-bottom, 0px))",
          boxShadow: "0 -12px 32px rgba(15, 23, 42, 0.18)",
          outline: "none",
          maxHeight: "80dvh",
          overflowY: "auto",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "2px 4px 8px" }}>
          <h2 id={titleId} style={{ fontSize: 13, fontWeight: 800, color: "#5e7290", textTransform: "uppercase", letterSpacing: "0.08em", margin: 0 }}>More</h2>
          <button type="button" onClick={onClose} aria-label="Close menu" style={{ width: 36, height: 36, borderRadius: 10, border: "1px solid #e2e8f0", background: "#fff", color: "#546679", display: "inline-flex", alignItems: "center", justifyContent: "center", cursor: "pointer" }}>
            <X size={16} />
          </button>
        </div>
        <button
          type="button"
          onClick={() => { onClose(); onSearch?.(); }}
          style={sheetRowStyle(false)}
        >
          <Search size={18} /> Search
        </button>
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink key={item.to} to={item.to} onClick={onClose} style={({ isActive }) => sheetRowStyle(isActive)}>
              <Icon size={18} /> {item.label}
            </NavLink>
          );
        })}
      </div>
    </>
  );
}

function MobileNav({ onSearch }: { onSearch?: () => void }) {
  const { pathname } = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  // The Zippy panel is a full-height slide-over at z-index 50; the nav (200)
  // sat on top of its composer on phones.
  const { open: zippyOpen } = useZippy();
  const inMore = MORE.some((item) => pathname === item.to || pathname.startsWith(`${item.to}/`));
  return (
    <>
      <nav className="mobile-nav" aria-label="Main" hidden={zippyOpen} style={{
        display: "none",
        position: "fixed",
        bottom: 0,
        left: 0,
        right: 0,
        zIndex: 200,
        background: "#ffffff",
        borderTop: "1px solid #e8eef5",
        padding: "6px 4px max(6px, env(safe-area-inset-bottom))",
        boxShadow: "0 -4px 20px rgba(15,23,42,0.08)",
      }}>
        <div style={{ display: "flex", justifyContent: "space-around", alignItems: "center", width: "100%", maxWidth: 560, margin: "0 auto" }}>
          {PRIMARY.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/pipeline" || item.to === "/tasks"}
                style={({ isActive }) => itemStyle(isActive || (item.to === "/prospecting" && pathname.startsWith("/contacts")))}
              >
                <Icon size={20} />
                <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: 0.2 }}>{item.label}</span>
              </NavLink>
            );
          })}
          <button
            type="button"
            onClick={() => setMoreOpen(true)}
            style={itemStyle(inMore)}
            aria-haspopup="dialog"
            aria-expanded={moreOpen}
          >
            <MoreHorizontal size={20} />
            <span style={{ fontSize: 10, fontWeight: 700, letterSpacing: 0.2 }}>More</span>
          </button>
        </div>
      </nav>
      {moreOpen && <MoreSheet onClose={() => setMoreOpen(false)} onSearch={onSearch} />}
    </>
  );
}

export default memo(MobileNav);
