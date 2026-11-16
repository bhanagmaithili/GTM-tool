"""What kind of asset a marketing asset is: a workspace picklist, so admins can add kinds in Settings → Fields & options."""
from __future__ import annotations

from gtm.platform.picklists import FieldMeta, register
from gtm.platform.picklists import PicklistOption as O

ENTITY = "marketing_asset"

KINDS = register(ENTITY, "kind", [
    O(value="page", label="Page"),
    O(value="post", label="Post"),
    O(value="article", label="Article"),
    O(value="newsletter", label="Newsletter"),
    O(value="community_card", label="Community card"),
    O(value="share_kit", label="Share kit"),
    O(value="ad", label="Ad"),
    O(value="video", label="Video"),
    O(value="other", label="Other"),
], FieldMeta(title="Marketing asset kinds", description="What kind of piece a marketing asset is. A tracked link takes its source and medium from the kind.", locked=("other",)))  # fmt: skip
