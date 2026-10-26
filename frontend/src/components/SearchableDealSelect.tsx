import { useEffect, useMemo, useRef, useState } from "react";
import { Briefcase, Check, ChevronDown, Loader2 } from "lucide-react";
import { dealsApi } from "../lib/api";
import type { Deal } from "../types";

type SearchableDealSelectProps = {
  value?: string;
  /** Only offer this account's deals. */
  companyId?: string;
  onChange: (deal?: Deal) => void;
  placeholder?: string;
  noneLabel?: string;
  disabled?: boolean;
  /** Display text for a deal's stage (defaults to the raw stage id). */
  stageLabel?: (stage: string) => string;
};

const MAX_RESULTS = 50;

/**
 * Deal picker that searches every deal the caller can see — or every deal of
 * `companyId` — instead of only the rows some page happens to have loaded.
 * The deals API has no text search, so the list is fetched once per account
 * (all pages) when the picker opens and filtered here by name/account/stage.
 */
export default function SearchableDealSelect({
  value,
  companyId,
  onChange,
  placeholder = "Select deal",
  noneLabel = "No deal",
  disabled = false,
  stageLabel = (stage) => stage,
}: SearchableDealSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [deals, setDeals] = useState<Deal[]>([]);
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [retainedDeal, setRetainedDeal] = useState<Deal>();
  const ref = useRef<HTMLDivElement | null>(null);
  const scopeKey = companyId ?? "__all__";

  const selectedDeal = useMemo(
    () => deals.find((deal) => deal.id === value) ?? (retainedDeal?.id === value ? retainedDeal : undefined),
    [deals, retainedDeal, value],
  );

  // Resolve a preselected deal's name without waiting for the list.
  useEffect(() => {
    if (!value || selectedDeal) return;
    let cancelled = false;
    dealsApi.get(value).then((deal) => {
      if (!cancelled) setRetainedDeal(deal);
    }).catch(() => undefined);
    return () => { cancelled = true; };
  }, [value, selectedDeal]);

  useEffect(() => {
    if (!open || loadedFor === scopeKey) return;
    let cancelled = false;
    setLoading(true);
    setLoadError("");
    // loading is cleared alongside the result: setting loadedFor re-runs this
    // effect (cancelling this request), so a .finally() would see cancelled.
    dealsApi.listAll(companyId).then((rows) => {
      if (cancelled) return;
      setDeals(rows);
      setLoadedFor(scopeKey);
      setLoading(false);
    }).catch((err) => {
      if (cancelled) return;
      setLoadError(err instanceof Error ? err.message : "Could not load deals.");
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [open, scopeKey, loadedFor, companyId]);

  useEffect(() => {
    const handleClick = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  const results = useMemo(() => {
    if (loadedFor !== scopeKey) return [];
    const needle = query.trim().toLowerCase();
    const matches = needle
      ? deals.filter((deal) => `${deal.name} ${deal.company_name ?? ""} ${deal.stage ?? ""}`.toLowerCase().includes(needle))
      : deals;
    return matches.slice(0, MAX_RESULTS);
  }, [deals, loadedFor, query, scopeKey]);

  const choose = (deal?: Deal) => {
    setRetainedDeal(deal);
    onChange(deal);
    setOpen(false);
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <div
        style={{
          width: "100%",
          minHeight: 42,
          borderRadius: 12,
          border: open ? "1px solid #bfd7fb" : "1px solid #d7e2ee",
          background: disabled ? "#f8fafc" : "#fff",
          padding: "0 12px",
          display: "flex",
          alignItems: "center",
          gap: 10,
          fontSize: 14,
          color: "#1f2d3d",
          boxShadow: open ? "0 0 0 4px rgba(191,215,251,0.35)" : "none",
          boxSizing: "border-box",
        }}
      >
        <Briefcase size={14} color="#7a96b0" />
        <input
          type="text"
          aria-label={placeholder}
          value={open ? query : (selectedDeal?.name ?? "")}
          disabled={disabled}
          onFocus={() => {
            if (!disabled) setOpen(true);
          }}
          onChange={(event) => {
            setOpen(true);
            setQuery(event.target.value);
          }}
          placeholder={open && selectedDeal ? selectedDeal.name : placeholder}
          style={{ flex: 1, height: 40, border: "none", outline: "none", background: "transparent", fontSize: 14, color: "#1f2d3d", minWidth: 0 }}
        />
        <button
          type="button"
          aria-label="Show deals"
          disabled={disabled}
          onClick={() => setOpen((current) => !current)}
          style={{ border: "none", background: "transparent", width: 24, height: 24, display: "inline-flex", alignItems: "center", justifyContent: "center", cursor: disabled ? "default" : "pointer", flexShrink: 0 }}
        >
          <ChevronDown size={14} color="#7a96b0" />
        </button>
      </div>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 8px)",
            left: 0,
            right: 0,
            borderRadius: 14,
            border: "1px solid #dbe6f2",
            background: "#fff",
            boxShadow: "0 18px 36px rgba(15,23,42,0.14)",
            zIndex: 40,
            overflow: "hidden",
          }}
        >
          <div style={{ maxHeight: 220, overflowY: "auto" }}>
            <button
              type="button"
              onClick={() => choose(undefined)}
              style={{ display: "block", width: "100%", textAlign: "left", padding: "10px 12px", border: "none", background: !value ? "#f0f6ff" : "transparent", color: !value ? "#175089" : "#60758b", fontSize: 13, fontWeight: !value ? 700 : 500, cursor: "pointer" }}
            >
              {noneLabel}
            </button>
            {loading ? (
              <div style={{ padding: "12px 14px", fontSize: 13, color: "#7a96b0", display: "flex", alignItems: "center", gap: 8 }}>
                <Loader2 size={14} className="animate-spin" />
                Loading deals...
              </div>
            ) : loadError ? (
              <div role="alert" style={{ padding: "12px 14px", fontSize: 13, color: "#b42336" }}>{loadError}</div>
            ) : results.length === 0 ? (
              <div style={{ padding: "12px 14px", fontSize: 13, color: "#7a96b0" }}>
                {query.trim() ? "No matching deals found." : companyId ? "This account has no deals yet." : "No deals yet."}
              </div>
            ) : (
              results.map((deal) => (
                <button
                  key={deal.id}
                  type="button"
                  onClick={() => choose(deal)}
                  style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, width: "100%", textAlign: "left", padding: "10px 12px", border: "none", background: value === deal.id ? "#f0f6ff" : "transparent", color: value === deal.id ? "#175089" : "#1f2d3d", fontSize: 13, fontWeight: value === deal.id ? 700 : 500, cursor: "pointer" }}
                >
                  <span style={{ minWidth: 0 }}>
                    <span style={{ display: "block" }}>{deal.name}</span>
                    <span style={{ display: "block", fontSize: 11.5, color: "#7a8ea4", fontWeight: 500 }}>
                      {deal.company_name || "No company"} · {deal.stage ? stageLabel(deal.stage) : "No stage"}
                    </span>
                  </span>
                  {value === deal.id ? <Check size={14} color="#175089" /> : null}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
