"""Constants for the Mammutmarsch integration."""
from __future__ import annotations

DOMAIN = "mammutmarsch"

# JSON backend of the mammutmarsch.de Next.js site (taken from the frontend
# bundle, there is no public API documentation).
API_BASE = "https://mm-backend-production-f4af.up.railway.app/api"
WEBSITE = "https://mammutmarsch.de"
PAGE_LIMIT = 100
MAX_PAGES = 20

CONF_REFRESH_TOKEN = "refresh_token"
CONF_USER_ID = "user_id"
CONF_LOCALE = "locale"
CONF_SCAN_INTERVAL = "scan_interval"

# The x-locale header selects the market of the website, not only the
# language: "de" (mammutmarsch.de) lists every event, "en" only the UK events,
# "dk", "es" and "se" their own markets.
LOCALES = ["de", "en", "dk", "es", "se"]
DEFAULT_LOCALE = "de"

# Event data changes a few times a week at most.
DEFAULT_SCAN_INTERVAL = 3600  # seconds
MIN_SCAN_INTERVAL = 900  # seconds

EVENT_CHANGED = f"{DOMAIN}_changed"

CARD_FILENAME = "mammutmarsch-card.js"
CARD_URL_PATH = f"/{DOMAIN}/{CARD_FILENAME}"
CARD_VERSION = "1"  # bump whenever the card changes, busts the frontend cache
