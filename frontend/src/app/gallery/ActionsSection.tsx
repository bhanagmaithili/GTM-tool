import { ArrowRight, Download, MoreHorizontal, Phone, Plus, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/shared/ui";
import { Row, Section } from "./parts";

const VARIANTS = ["primary", "accent", "secondary", "ghost", "danger"] as const;

export function ActionsSection() {
  const [saving, setSaving] = useState(false);
  const save = () => {
    setSaving(true);
    window.setTimeout(() => setSaving(false), 1400);
  };
  return (
    <Section
      id="buttons"
      title="Buttons"
      description="Ink is the one main action on a surface; blue marks a create or AI action. Press any of them to feel the pressed state, and Tab to see the focus ring."
    >
      <Row label="Variants">
        {VARIANTS.map((variant) => (
          <Button key={variant} variant={variant}>
            {variant === "danger" ? <Trash2 /> : null}
            {variant[0].toUpperCase() + variant.slice(1)}
          </Button>
        ))}
      </Row>
      <Row label="Sizes" hint="xs · sm · md">
        <Button size="xs">Extra small</Button>
        <Button size="sm">Small</Button>
        <Button size="md">Medium</Button>
        <Button size="sm" variant="primary">
          <Plus /> New deal
        </Button>
        <Button size="sm" variant="accent">
          <Sparkles /> Ask Zippy
        </Button>
      </Row>
      <Row label="Icon buttons">
        <Button size="icon" variant="secondary" aria-label="Call">
          <Phone />
        </Button>
        <Button size="icon" variant="ghost" aria-label="More actions">
          <MoreHorizontal />
        </Button>
        <Button size="icon-sm" variant="ghost" aria-label="Add">
          <Plus />
        </Button>
        <Button size="icon" variant="primary" aria-label="Download">
          <Download />
        </Button>
      </Row>
      <Row label="States" hint="loading · disabled">
        <Button variant="primary" loading={saving} onClick={save}>
          {saving ? "Saving…" : "Save (click me)"}
        </Button>
        <Button loading>Loading</Button>
        <Button disabled>Disabled</Button>
        <Button variant="primary" disabled>
          Disabled primary
        </Button>
        <Button variant="ghost" disabled>
          Disabled ghost
        </Button>
      </Row>
      <Row label="As a link" hint="asChild">
        <Button asChild variant="secondary">
          <a href="#buttons">
            Open full page <ArrowRight />
          </a>
        </Button>
        <Button asChild variant="ghost" size="sm">
          <a href="#buttons">Ghost link</a>
        </Button>
      </Row>
    </Section>
  );
}
