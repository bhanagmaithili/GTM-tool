import { useSearchParams } from "react-router-dom";

import { Segmented } from "@/shared/ui";
import { AttainmentTab } from "../AttainmentTab";
import { ForecastTab } from "../ForecastTab";
import type { TabProps } from "../tabProps";
import { ConversionView } from "./ConversionView";
import { PipelineView } from "./PipelineView";

const VIEWS = [
  { value: "pipeline", label: "Pipeline" },
  { value: "forecast", label: "Forecast" },
  { value: "attainment", label: "Attainment" },
  { value: "conversion", label: "Conversion" },
] as const;
type View = (typeof VIEWS)[number]["value"];

/** Deals in one place: the pipeline, the forecast, attainment against quota and true conversion. */
export function DealsView({ scope }: TabProps) {
  const [params, setParams] = useSearchParams();
  const raw = params.get("view");
  const view: View = VIEWS.some((item) => item.value === raw) ? (raw as View) : "pipeline";
  return (
    <div className="flex flex-col gap-4">
      <Segmented
        label="Deals view"
        className="self-start"
        options={VIEWS.map((item) => ({ value: item.value, label: item.label }))}
        value={view}
        onChange={(next) => {
          const updated = new URLSearchParams(params);
          if (next === "pipeline") updated.delete("view");
          else updated.set("view", next);
          setParams(updated, { replace: true });
        }}
      />
      {view === "pipeline" ? <PipelineView scope={scope} /> : null}
      {view === "forecast" ? <ForecastTab scope={scope} /> : null}
      {view === "attainment" ? <AttainmentTab scope={scope} /> : null}
      {view === "conversion" ? <ConversionView scope={scope} /> : null}
    </div>
  );
}
