import { useEffect, useState } from "react";

import { BeaconWordmark } from "@/app/shell/BeaconWordmark";
import { useTheme } from "@/shared/session/theme";
import { Badge, Segmented } from "@/shared/ui";
import { ActionsSection } from "./ActionsSection";
import { DataSection } from "./DataSection";
import { FeedbackSection } from "./FeedbackSection";
import { FormsSection } from "./FormsSection";
import { LayoutSection } from "./LayoutSection";
import { MotionSection } from "./MotionSection";
import { OverlaySection } from "./OverlaySection";
import { TokensSection } from "./TokensSection";

const SECTIONS = [
  ["tokens", "Tokens"],
  ["motion", "Motion"],
  ["buttons", "Buttons"],
  ["forms", "Forms and controls"],
  ["feedback", "Feedback"],
  ["overlays", "Overlays"],
  ["data", "Tables and filters"],
  ["layout", "Layout"],
];

/** Previews reduced motion for this page through the attribute motion.css also honours. */
function useMotionPreview(): ["full" | "reduce", (value: "full" | "reduce") => void] {
  const [motion, setMotion] = useState<"full" | "reduce">("full");
  useEffect(() => {
    const root = document.documentElement;
    if (motion === "reduce") root.dataset.motion = "reduce";
    else delete root.dataset.motion;
    return () => {
      delete root.dataset.motion;
    };
  }, [motion]);
  return [motion, setMotion];
}

/**
 * Every UI kit component in its variants and states, for checking design work in a browser.
 * Development only: App.tsx routes here only when import.meta.env.DEV, so production builds leave it out.
 */
export default function GalleryPage() {
  const [theme, setTheme] = useTheme();
  const [motion, setMotion] = useMotionPreview();
  return (
    <div className="h-dvh overflow-y-auto bg-surface font-ui text-sm text-fg">
      <header className="sticky top-0 z-20 flex h-12 items-center gap-3 border-b border-line bg-surface px-4 md:px-6">
        <BeaconWordmark />
        <span className="text-sm font-medium text-fg-muted max-sm:hidden">UI kit</span>
        <Badge tone="warning" className="max-sm:hidden">
          Development only
        </Badge>
        <div className="ml-auto flex items-center gap-2">
          <Segmented
            label="Motion"
            options={[
              { value: "full", label: "Motion" },
              { value: "reduce", label: "Reduced" },
            ]}
            value={motion}
            onChange={setMotion}
          />
          <Segmented
            label="Theme"
            options={[
              { value: "light", label: "Light" },
              { value: "dark", label: "Dark" },
            ]}
            value={theme}
            onChange={setTheme}
          />
        </div>
      </header>
      <div className="mx-auto flex max-w-6xl gap-10 px-4 md:px-6">
        <nav aria-label="Sections" className="sticky top-12 hidden h-[calc(100dvh-3rem)] w-40 shrink-0 flex-col gap-px overflow-y-auto py-10 lg:flex">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="rounded-md px-2 py-1 text-sm text-fg-muted hover:bg-surface-overlay hover:text-fg">
              {label}
            </a>
          ))}
        </nav>
        <main className="min-w-0 flex-1 pb-24">
          <TokensSection />
          <MotionSection />
          <ActionsSection />
          <FormsSection />
          <FeedbackSection />
          <OverlaySection />
          <DataSection />
          <LayoutSection />
        </main>
      </div>
    </div>
  );
}
