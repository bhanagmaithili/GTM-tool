import { NavLink, Outlet } from "react-router-dom";

// Marketing Inbound — marketing-sourced accounts and prospects, kept out of
// Account Sourcing and Prospecting and worked end to end here. The Accounts and
// Prospects views are the regular Account Sourcing / Prospecting screens; while
// the URL is under /marketing-inbound the API layer scopes every list, summary,
// export and bulk call to marketing leads (see withLeadOrigin in lib/api/core.ts).
const TABS = [
  { to: "accounts", label: "Accounts" },
  { to: "prospects", label: "Prospects" },
  { to: "report", label: "Report" },
];

const LINE = "#e3e9f2";
const SUB = "#5f7390";

export default function MarketingInbound() {
  return (
    // minmax(0, 1fr): without it the single grid column grows to fit the widest
    // child (the prospects table) and pushes the whole page past the viewport.
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 12, minWidth: 0 }}>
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
      <div style={{ minWidth: 0 }}>
        <Outlet />
      </div>
    </div>
  );
}
