import type { QueueItem } from "../types";
import { approveParts } from "./approve";
import { dealParts } from "./deals";
import { decideParts } from "./decide";
import { deliveryParts, fitAccountParts } from "./delivery";
import { noCampaignParts } from "./noCampaign";
import { meetingParts } from "./meetings";
import type { RowContext, RowParts } from "./shared";
import { workParts } from "./work";

/** How each kind of item reads as a row. */
export function partsFor(item: QueueItem, ctx: RowContext): RowParts {
  switch (item.kind) {
    case "needs_you":
      return deliveryParts(item);
    case "fit_account":
      return fitAccountParts(item);
    case "no_campaign":
      return noCampaignParts(item);
    case "deal_drafts":
    case "campaign_steps":
    case "pricing":
    case "research":
    case "partner_research":
    case "backlog":
    case "agency":
    case "older":
    case "pauses_review":
    case "prospects_review":
    case "to_fix":
      return approveParts(item);
    case "missing_notes":
    case "log_outcome":
    case "link_account":
      return meetingParts(item, ctx);
    case "qualify":
    case "reply":
    case "suggestion":
    case "intent":
    case "escalation":
      return decideParts(item, ctx);
    case "deal_move":
    case "cooling":
    case "close_date":
    case "meddpicc":
    case "move_ask":
      return dealParts(item, ctx);
    default:
      return workParts(item, ctx);
  }
}
