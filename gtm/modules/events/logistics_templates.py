"""The default lists from the requirement (7.1, 7.2, 4.3). Template data only: no event's own details live here."""
from __future__ import annotations

TRAVEL_ITEMS: tuple[tuple[str, str], ...] = (
    ("flights", "Flights booked"),
    ("visa", "Visa"),
    ("hotel", "Hotel booked"),
    ("transport", "Local transport"),
    ("forex", "Forex"),
    ("event_pass", "Event pass registered in the traveller's name"),
)
ITEM_STATUSES = ("pending", "done", "not_needed")
# Only for international trips.
INTERNATIONAL_ONLY = frozenset({"visa", "forex"})
REGIONS = ("california", "central_us", "east_coast", "london", "other")
# A suggestion only (Rakesh's rule): a car for California and the central US, public transport for the East Coast and London.
TRANSPORT_SUGGESTION: dict[str, str] = {"california": "car", "central_us": "car", "east_coast": "public transport", "london": "public transport"}

GROUPS = ("Structure", "Furniture", "Power and screens", "Engagement", "Small items", "Organiser services")
BOOTH_STATUSES = ("have", "covered_by_package", "to_buy", "to_ship", "not_needed")
# (group, key, name, qty)
BOOTH_TEMPLATE: tuple[tuple[str, str, str, int], ...] = (
    ("Structure", "backdrop_frame", "Backdrop frame (10 by 10 or 20 by 10)", 1),
    ("Structure", "backdrop_print", "Backdrop print for this event (new or reused)", 1),
    ("Structure", "backdrop_cover", "Backdrop cover", 1),
    ("Structure", "flooring", "Flooring or foam tiles (if the venue is not carpeted)", 1),
    ("Furniture", "table", "6-foot table", 1),
    ("Furniture", "tablecloth", "Tablecloth", 1),
    ("Furniture", "podium", "2 by 4 podium (the booth box converted)", 1),
    ("Furniture", "podium_cover", "Podium cover", 1),
    ("Furniture", "chairs", "Folding chairs", 2),
    ("Power and screens", "electricity", "Electricity ordered for the booth", 1),
    ("Power and screens", "extension_boxes", "Extension boxes (at least 3)", 3),
    ("Power and screens", "tv", "TV, stand and screws", 1),
    ("Power and screens", "game_monitor", "Monitor for the game", 1),
    ("Power and screens", "hdmi_cables", "HDMI to USB-C cables", 2),
    ("Power and screens", "demo_laptop", "Demo laptop", 1),
    ("Power and screens", "wifi_tested", "Wi-Fi tested", 1),
    ("Engagement", "raffle_or_game", "Raffle, spin the wheel, or the professional-services PC game", 1),
    ("Engagement", "sign_holders", "Acrylic sign holders for the game and raffle signs", 2),
    ("Engagement", "card_bowl", "Bowl for business cards", 1),
    ("Small items", "visiting_cards", "Visiting cards", 1),
    ("Small items", "sweets", "Chocolates and mints, with bowls", 1),
    ("Small items", "cutters", "Scissors and paper cutters", 1),
    ("Small items", "toolkit", "Toolkit (at least two screwdrivers and bolt removers)", 1),
    ("Small items", "zip_ties", "Zip ties", 1),
    ("Small items", "tape", "Tape and double-sided tape", 1),
    ("Small items", "pens", "Pens and markers", 1),
    ("Small items", "steamer", "Garment steamer for the backdrop and tablecloth", 1),
    ("Small items", "wipes", "Wipes and sanitiser", 1),
    ("Organiser services", "org_carpet", "Carpet", 1),
    ("Organiser services", "org_furniture", "Furniture", 1),
    ("Organiser services", "org_electricity", "Electricity", 1),
    ("Organiser services", "org_lead_retrieval", "Lead retrieval device", 1),
    ("Organiser services", "org_cleaning", "Booth cleaning", 1),
    ("Organiser services", "org_storage", "Overnight storage", 1),
    ("Organiser services", "org_insurance", "Insurance certificate", 1),
)

ONSITE_TEMPLATE: tuple[tuple[str, str], ...] = (
    ("meeting_qr", "Meeting QR code works"),
    ("scanner_licences", "Lead scanner licences ready"),
    ("phone_capture", "Conversation capture tested on every booth phone"),
)

PROMOTION_TYPES = ("post", "ad", "email", "landing", "tag", "signature")
PROMOTION_STATUSES = ("planned", "in_progress", "done")
GOODIE_KINDS = ("brochure", "kit", "swag", "premium", "uniform", "other")
LOCATIONS = ("sf_office", "india_office")
CONDITIONS = ("new", "good", "worn", "damaged")
SHIPMENT_STATUSES = ("planned", "booked", "in_transit", "delivered", "returned")
