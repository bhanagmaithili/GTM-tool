"""Every tool the CRM can read, by key. Order is the order the screen lists them."""

from __future__ import annotations

from gtm.modules.tool_sync.beacontrack_spec import SPEC as BEACONTRACK
from gtm.modules.tool_sync.brevo_spec import SPEC as BREVO
from gtm.modules.tool_sync.crustdata_spec import SPEC as CRUSTDATA
from gtm.modules.tool_sync.framer_spec import SPEC as FRAMER
from gtm.modules.tool_sync.g2_spec import SPEC as G2
from gtm.modules.tool_sync.google_ads_spec import SPEC as GOOGLE_ADS
from gtm.modules.tool_sync.linkedin_ads_spec import SPEC as LINKEDIN_ADS
from gtm.modules.tool_sync.linkedin_leads_spec import SPEC as LINKEDIN_LEADS
from gtm.modules.tool_sync.linkedin_page_spec import SPEC as LINKEDIN_PAGE
from gtm.modules.tool_sync.prospeo_spec import SPEC as PROSPEO
from gtm.modules.tool_sync.reddit_ads_spec import SPEC as REDDIT_ADS
from gtm.modules.tool_sync.reddit_api_spec import SPEC as REDDIT_API
from gtm.modules.tool_sync.serpapi_spec import SPEC as SERPAPI
from dataclasses import replace

from gtm.modules.tool_sync.spec import Field, ToolSpec
from gtm.modules.tool_sync.video_spec import SPEC as VIDEO
from gtm.modules.tool_sync.youtube_spec import SPEC as YOUTUBE
from gtm.modules.tool_sync.zoom_spec import SPEC as ZOOM

# The one optional, non-secret field every tool carries: a name typed once on the Settings card, shown on Workflows > Connections beside the id. No lookup is made to find it; the tool is 'ready' without it.
NAME_FIELD = Field("display_name", "Name (shown on Workflows > Connections)", optional=True)


def _named(spec: ToolSpec) -> ToolSpec:
    return spec if any(f.name == NAME_FIELD.name for f in spec.fields) else replace(spec, fields=(*spec.fields, NAME_FIELD))


SPECS: dict[str, ToolSpec] = {
    s.tool: _named(s) for s in (BREVO, G2, LINKEDIN_PAGE, LINKEDIN_ADS, LINKEDIN_LEADS, REDDIT_ADS, GOOGLE_ADS, YOUTUBE, BEACONTRACK, VIDEO, ZOOM, FRAMER, REDDIT_API, CRUSTDATA, PROSPEO, SERPAPI)
}
