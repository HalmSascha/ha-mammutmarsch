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
CONF_STORE_PASSWORD = "store_password"  # form field only, never stored
CONF_LOCALE = "locale"
CONF_UPDATE_HOURS = "update_interval_hours"

# The x-locale header selects the market of the website, not only the
# language: "de" (mammutmarsch.de) lists every event, "en" only the UK events,
# "dk", "es" and "se" their own markets.
LOCALES = ["de", "en", "dk", "es", "se"]
DEFAULT_LOCALE = "de"

# Update interval in hours. Event data changes a few times a week at most,
# so the backend is asked at most twice a day.
DEFAULT_UPDATE_HOURS = 12
MIN_UPDATE_HOURS = 12
MAX_UPDATE_HOURS = 168

EVENT_CHANGED = f"{DOMAIN}_changed"

# Lovelace cards in www/: file name and version. Bump the version whenever the
# card changes, it busts the frontend cache.
CARDS = {
    "mammutmarsch-card.js": "5",
    "mammutmarsch-ticket-card.js": "1",
}
