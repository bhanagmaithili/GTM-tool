import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, PhoneCall } from "lucide-react";

import { telHref } from "@/features/prospects/links";
import { callRoute, dial, dialCall, getCallRouteQueryKey, setCallPreference } from "@/shared/api/generated/calling/calling";
import type { CallRouteTool } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Tooltip, toast } from "@/shared/ui";
import { readyDock } from "./dial";

type Tool = NonNullable<CallRouteTool>;
const LABELS: Record<Tool, string> = { phone: "Phone", aircall: "Aircall" };

export interface Dialed {
  tool: Tool;
  dialId: string | null;
}

interface Props {
  prospectId: string;
  phone: string;
  /** Why they can't be called from here, when they can't. */
  callOff?: string | null;
  onDialed: (dialed: Dialed) => void;
}

/** Call, with the tool the calling rules pick for this number, and a menu to use the other one this once (spec 54.3). */
export function CallButton({ prospectId, phone, callOff, onDialed }: Props) {
  const queryClient = useQueryClient();
  const params = { prospect_id: prospectId, phone };
  const route = useQuery({ queryKey: getCallRouteQueryKey(params), queryFn: () => callRoute(params), enabled: phone.length >= 3, staleTime: 60_000 });
  const found = route.data;
  const disabled = !phone || Boolean(callOff);

  const byPhone = () => {
    window.location.href = telHref(phone);
    onDialed({ tool: "phone", dialId: null });
  };

  const call = async (chosen?: Tool) => {
    const tool = chosen ?? found?.tool;
    if (!tool) return;
    if (tool === "phone") {
      if (found?.fallback && !chosen) toast.info(found.fallback);
      byPhone();
      return;
    }
    try {
      const docked = await readyDock();
      const out = await dial({ prospect_id: prospectId, phone, tool: chosen ?? null, via: docked ? "dock" : "app" });
      if (out.tool === "aircall") {
        const dialId = out.dial_id ?? null;
        if (docked && dialId) {
          const sent = await docked.dial(phone, (callId) => void dialCall(dialId, { call_id: callId }).catch(() => undefined));
          if (sent) toast.success(out.message ?? "Calling from the Aircall phone");
          else toast.warning("The Aircall phone couldn't dial", { description: "If you're already on a call, end it and press Call again, or dial in the phone." });
        } else {
          toast.success(out.message ?? "Aircall is ringing your Aircall app");
        }
        onDialed({ tool: "aircall", dialId });
      } else {
        toast.info(out.message ?? "This call goes by Phone");
        byPhone();
      }
    } catch {
      toast.info("Aircall couldn't be reached, so this call goes by Phone");
      byPhone();
    }
  };

  const prefer = async (tool: Tool) => {
    if (!found?.country) return;
    try {
      await setCallPreference({ country: found.country, tool });
      await queryClient.invalidateQueries({ queryKey: getCallRouteQueryKey(params) });
      toast.success(`${found.country} numbers now go by ${LABELS[tool]} for you`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't save");
    }
  };

  const label = found?.tool ? `Call · ${LABELS[found.tool]}` : found ? "Call · choose" : "Call";
  const menu = Boolean(found && (found.can_choose || !found.tool));
  return (
    <span className="inline-flex items-center">
      <Tooltip content={callOff ?? (found ? [found.why, found.fallback].filter(Boolean).join(" ") : "Dial with this device's phone app")}>
        <Button size="sm" variant="primary" data-tour="call-dial" disabled={disabled || (found !== undefined && !found.tool)} onClick={() => void call()} className={menu ? "rounded-r-none" : undefined}>
          <PhoneCall /> {label}
        </Button>
      </Tooltip>
      {menu ? (
        <Menu>
          <MenuTrigger asChild>
            <Button size="sm" variant="primary" aria-label="Call with another tool" disabled={disabled} className="rounded-l-none border-l border-accent-fg/20 px-1.5" data-tour="call-tool-menu">
              <ChevronDown />
            </Button>
          </MenuTrigger>
          <MenuContent align="start">
            <MenuLabel>{found?.tool ? "This call only" : "Pick the tool for this call"}</MenuLabel>
            {(["phone", "aircall"] as Tool[]).map((tool) => (
              <MenuItem key={tool} onSelect={() => void call(tool)}>
                Call with {LABELS[tool]}
              </MenuItem>
            ))}
            {found?.country && found.can_choose ? (
              <>
                <MenuSeparator />
                <MenuLabel>Every {found.country} number</MenuLabel>
                {(["phone", "aircall"] as Tool[]).map((tool) => (
                  <MenuItem key={tool} onSelect={() => void prefer(tool)}>
                    Always use {LABELS[tool]}
                  </MenuItem>
                ))}
              </>
            ) : null}
          </MenuContent>
        </Menu>
      ) : null}
    </span>
  );
}
