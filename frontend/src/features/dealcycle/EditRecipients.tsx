import { Plus, Users, X } from "lucide-react";
import { useState } from "react";

import { useGetDealDraftRecipients } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { RecipientOption } from "@/shared/api/generated/model";
import { Button, Popover, PopoverContent, PopoverTrigger } from "@/shared/ui";

const lower = (value: string) => value.trim().toLowerCase();
const UNSUBSCRIBED = "Unsubscribed from outreach";
const UNSUBSCRIBED_WHY = "They opted out of outreach campaigns. A one-to-one email about their deal can still go, so you may add them.";

/** A small badge: this person unsubscribed from outreach. Marked, not blocked. */
function UnsubscribedBadge() {
  return (
    <span title={UNSUBSCRIBED_WHY} className="inline-flex items-center rounded-full bg-tag-amber-bg px-1.5 py-0.5 text-[10px] font-medium text-tag-amber-fg">
      {UNSUBSCRIBED}
    </span>
  );
}
const SOURCE: Record<string, string> = {
  deal: "On the deal",
  invite: "On the meeting's invite",
  team: "Deal team",
};

/** One of the To or Copy lines of an email being edited: addresses as chips, a box to type one, and a list of the people on the deal to tick. */
function RecipientField({
  label,
  value,
  onChange,
  options,
  disabled,
  other,
}: {
  label: string;
  value: string[];
  onChange: (next: string[]) => void;
  options: RecipientOption[];
  disabled?: boolean;
  other: string[];
}) {
  const [typed, setTyped] = useState("");
  const [open, setOpen] = useState(false);
  const has = (email: string) =>
    value.some((item) => lower(item) === lower(email));
  const add = (email: string) =>
    !has(email) && onChange([...value, lower(email)]);
  const remove = (email: string) =>
    onChange(value.filter((item) => lower(item) !== lower(email)));
  const commit = () => {
    const parts = typed.split(/[\s,;]+/).filter((part) => part.includes("@"));
    parts.forEach(add);
    if (parts.length || !typed.trim()) setTyped("");
  };
  const optionOf = (email: string) => options.find((option) => option.email && lower(option.email) === lower(email));
  const nameOf = (email: string) =>
    options.find(
      (option) => option.email && lower(option.email) === lower(email),
    )?.name;
  return (
    <div
      className="flex flex-col gap-1"
      data-tour={`cycle-edit-${label.toLowerCase()}`}
    >
      <p className="text-xs font-medium text-fg">{label}</p>
      <div className="flex flex-wrap items-center gap-1.5">
        {value.map((email) => (
          <span
            key={email}
            className="inline-flex max-w-full items-center gap-1 rounded-full border border-line bg-surface-overlay py-0.5 pl-2 pr-1 text-xs text-fg"
          >
            <span className="break-all" title={email}>
              {nameOf(email) ?? email}
            </span>
            {optionOf(email)?.unsubscribed ? <UnsubscribedBadge /> : null}
            <button
              type="button"
              aria-label={`Remove ${email} from ${label}`}
              disabled={disabled}
              className="rounded-full p-0.5 hover:bg-line"
              onClick={() => remove(email)}
            >
              <X aria-hidden className="size-3" />
            </button>
          </span>
        ))}
        <input
          value={typed}
          disabled={disabled}
          aria-label={`Add an address to ${label}`}
          placeholder="Type an address"
          className="min-w-32 flex-1 rounded border border-transparent bg-transparent px-1 py-0.5 text-xs text-fg outline-none focus:border-line"
          onChange={(event) => setTyped(event.target.value)}
          onBlur={commit}
          onKeyDown={(event) => {
            if (["Enter", ",", ";", " "].includes(event.key) && typed.trim()) {
              event.preventDefault();
              commit();
            }
          }}
        />
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost" disabled={disabled}>
              <Users aria-hidden className="size-3.5" /> People on this deal
            </Button>
          </PopoverTrigger>
          <PopoverContent
            align="start"
            className="flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-1 p-2 text-sm"
          >
            {!options.length ? (
              <p className="px-1 text-fg-muted">Nobody to offer yet.</p>
            ) : null}
            <ul className="flex max-h-72 flex-col overflow-y-auto">
              {options.map((option) => {
                const email = option.email;
                const ticked = !!email && has(email);
                const alsoOther =
                  !!email && other.some((item) => lower(item) === lower(email));
                return (
                  <li key={`${option.source}-${email ?? option.name}`}>
                    <label
                      className={`flex items-start gap-2 rounded px-2 py-1.5 ${option.selectable ? "cursor-pointer hover:bg-surface-overlay" : "cursor-not-allowed opacity-60"}`}
                    >
                      <input
                        type="checkbox"
                        className="mt-1"
                        checked={ticked}
                        disabled={!option.selectable || !email}
                        onChange={() =>
                          email && (ticked ? remove(email) : add(email))
                        }
                        aria-label={`${option.name}${option.selectable ? "" : ` (${option.reason})`}`}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block break-words text-fg">
                          {option.name}
                          {option.attended ? (
                            <span className="ml-1.5 text-xs text-fg-muted">
                              was in the meeting
                            </span>
                          ) : null}
                        </span>
                        <span className="block break-all text-xs text-fg-muted">
                          {[
                            email ?? "No email",
                            option.role,
                            SOURCE[option.source],
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                        {option.unsubscribed ? <UnsubscribedBadge /> : null}
                        {option.reason ? (
                          <span className="block text-xs text-tag-amber-fg">
                            {option.reason}
                          </span>
                        ) : null}
                        {alsoOther && !ticked ? (
                          <span className="block text-xs text-fg-muted">
                            Already on the other line
                          </span>
                        ) : null}
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </PopoverContent>
        </Popover>
      </div>
    </div>
  );
}

/** To and Copy while a draft is edited. "Add everyone who was in the meeting" copies the invite's people who can be written to (they usually get the minutes). */
export function EditRecipients({
  draftId,
  to,
  cc,
  onChange,
  disabled,
}: {
  draftId: string;
  to: string[];
  cc: string[];
  onChange: (next: { to: string[]; cc: string[] }) => void;
  disabled?: boolean;
}) {
  const found = useGetDealDraftRecipients(draftId);
  const options = found.data?.options ?? [];
  const attendees = found.data?.attendees ?? [];
  const missing = attendees.filter(
    (email) => ![...to, ...cc].some((item) => lower(item) === lower(email)),
  );
  return (
    <div className="flex flex-col gap-2" data-tour="cycle-edit-recipients">
      <RecipientField
        label="To"
        value={to}
        options={options}
        other={cc}
        disabled={disabled}
        onChange={(next) => onChange({ to: next, cc })}
      />
      <RecipientField
        label="Copy"
        value={cc}
        options={options}
        other={to}
        disabled={disabled}
        onChange={(next) => onChange({ to, cc: next })}
      />
      {missing.length ? (
        <div>
          <Button
            size="sm"
            variant="ghost"
            disabled={disabled}
            onClick={() => onChange({ to, cc: [...cc, ...missing.map(lower)] })}
          >
            <Plus aria-hidden className="size-3.5" /> Copy everyone who was in
            the meeting ({missing.length})
          </Button>
        </div>
      ) : null}
      {found.isError ? (
        <p className="text-xs text-fg-muted">
          The list of people didn't load. You can still type addresses.
        </p>
      ) : null}
    </div>
  );
}
