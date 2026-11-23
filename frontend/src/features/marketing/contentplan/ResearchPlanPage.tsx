import { useSearchParams } from "react-router-dom";

import { PlanPage } from "./PlanPage";
import { ResearchPage } from "./ResearchPage";

type Tab = "research" | "plan";
const TABS: { key: Tab; label: string }[] = [{ key: "research", label: "Research" }, { key: "plan", label: "Plan" }];

/** Research and plan: ONE page, two tabs in the order the work flows (decide the keywords, then schedule): Research (the default) and Plan. Each tab body is the page that was its own menu item; their own addresses redirect here, keeping ?slot=. */
export default function ResearchPlanPage() {
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "plan" || (!params.get("tab") && params.get("slot")) ? "plan" : "research"; // an older Plan link carried only ?slot=
  const choose = (key: Tab) => { const next = new URLSearchParams(params); next.set("tab", key); next.delete("slot"); setParams(next, { replace: true }); };
  return (
    <div className="flex min-h-full flex-col">
      <div role="tablist" aria-label="Research and plan" className="flex flex-wrap gap-1.5 border-b border-line bg-surface px-4 pt-3 pb-2 md:px-6">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} onClick={() => choose(t.key)}
            className={`rounded-full border px-3 py-1 text-xs ${tab === t.key ? "border-accent bg-accent/10 font-medium text-fg" : "border-line-subtle bg-surface text-fg-muted hover:text-fg"}`}>{t.label}</button>
        ))}
      </div>
      {tab === "research" ? <ResearchPage /> : <PlanPage />}
    </div>
  );
}
