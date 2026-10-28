import { cn } from "@/shared/lib/cn";
import { Row, Section } from "./parts";

// Full class names, so Tailwind sees them: each swatch is the token it names.
const SURFACES = [
  ["surface", "bg-surface"],
  ["surface-raised", "bg-surface-raised"],
  ["surface-overlay", "bg-surface-overlay"],
  ["surface-floating", "bg-surface-floating"],
  ["surface-hover", "bg-surface-hover"],
  ["sidebar", "bg-sidebar"],
  ["selected", "bg-selected"],
  ["accent-soft", "bg-accent-soft"],
  ["brand-soft", "bg-brand-soft"],
];
const INKS = [
  ["ink", "bg-ink"],
  ["accent", "bg-accent"],
  ["brand", "bg-brand"],
  ["success", "bg-success"],
  ["warning", "bg-warning"],
  ["danger", "bg-danger"],
];
const TEXT = [
  ["fg", "text-fg"],
  ["fg-muted", "text-fg-muted"],
  ["fg-subtle", "text-fg-subtle"],
  ["accent", "text-accent"],
  ["success", "text-success"],
  ["warning", "text-warning"],
  ["danger", "text-danger"],
];
const SERIES = ["bg-series-1", "bg-series-2", "bg-series-3", "bg-series-4", "bg-series-5", "bg-series-6"];
const SHADOWS = [
  ["card · resting", "shadow-card"],
  ["raised · hover", "shadow-raised"],
  ["pop · menus", "shadow-pop"],
  ["modal · dialogs", "shadow-modal"],
];
const RADII = [
  ["sm · 4px", "rounded-sm"],
  ["md · 6px", "rounded-md"],
  ["lg · 8px", "rounded-lg"],
  ["xl · 12px", "rounded-xl"],
];

function Swatch({ name, className }: { name: string; className: string }) {
  return (
    <div className="flex w-24 flex-col gap-1.5">
      <div className={cn("h-12 rounded-md border border-line", className)} />
      <code className="truncate text-2xs text-fg-muted">{name}</code>
    </div>
  );
}

export function TokensSection() {
  return (
    <Section id="tokens" title="Tokens" description="Warm neutrals, ink for the main action, Beacon blue for create and AI, the leaf-green brand for what's live. Every colour switches with the theme.">
      <Row label="Surfaces" hint="floating: menus, dialogs">
        {SURFACES.map(([name, className]) => (
          <Swatch key={name} name={name} className={className} />
        ))}
      </Row>
      <Row label="Solid">
        {INKS.map(([name, className]) => (
          <Swatch key={name} name={name} className={className} />
        ))}
      </Row>
      <Row label="Text">
        {TEXT.map(([name, className]) => (
          <span key={name} className={cn("w-24 text-sm font-medium", className)}>
            {name}
          </span>
        ))}
      </Row>
      <Row label="Chart series" hint="fixed order, never cycled">
        {SERIES.map((className, index) => (
          <Swatch key={className} name={`series-${index + 1}`} className={className} />
        ))}
      </Row>
      <Row label="Elevation" hint="deeper in dark mode" className="gap-4">
        {SHADOWS.map(([name, className]) => (
          <div key={name} className={cn("grid h-16 w-32 place-items-center rounded-lg border border-line bg-surface-floating text-xs text-fg-muted", className)}>
            {name}
          </div>
        ))}
      </Row>
      <Row label="Radius" hint="controls md, cards lg, dialogs xl">
        {RADII.map(([name, className]) => (
          <div key={name} className={cn("grid h-14 w-24 place-items-center border border-line bg-surface-raised text-2xs text-fg-muted", className)}>
            {name}
          </div>
        ))}
      </Row>
      <Row label="Type" hint="Inter, 13px body">
        <div className="flex flex-col gap-1">
          <span className="text-xl font-semibold tracking-tight">Record title · 20 semibold</span>
          <span className="text-base font-semibold tracking-tight">Page title · 16 semibold</span>
          <span className="text-sm font-medium">Section label · 13 medium</span>
          <span className="text-sm text-fg-muted">Body · 13 regular, muted</span>
          <span className="text-xs text-fg-subtle">Meta · 12 regular, subtle</span>
          <span className="text-2xs font-medium text-fg-subtle uppercase">Eyebrow · 11 medium</span>
        </div>
      </Row>
    </Section>
  );
}
