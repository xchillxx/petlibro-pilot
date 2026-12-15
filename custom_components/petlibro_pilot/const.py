"""Konstanten für Petlibro Pilot."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "petlibro_pilot"

API_BASE_URL = "https://api.us.petlibro.com"
# Kennungen der Android-App; ohne sie lehnt die Cloud den Login ab.
APP_ID = 1
APP_SN = "c35772530d1041699c87fe62348507a8"
APP_VERSION = "1.3.45"
LOGIN_COUNTRY = "US"
PASSWORD_MAX_LENGTH = 18  # Petlibro lehnt längere Passwörter ab (ILLEGAL_PASSWORD)

CONF_TOKEN = "token"
CONF_COUNTRY = "country"
CONF_SCHEDULES = "schedules"

UPDATE_INTERVAL = timedelta(seconds=60)

PLATES = (1, 2, 3)
DEFAULT_DURATION_MIN = 30
MIN_DURATION_MIN = 1
MAX_DURATION_MIN = 720

# Drehen: jeder Befehl dreht um eine Kachel weiter.
ROTATE_MAX_STEPS = 4
ROTATE_POLL_SECONDS = 2.0
ROTATE_TIMEOUT_SECONDS = 20.0
# Nach dem Öffnen auf die Feed-ID warten (nötig zum Schließen).
FEED_ID_TIMEOUT_SECONDS = 10.0
# Platzhalter der Cloud für „keine manuelle Fütterung offen“.
NO_FEED_ID = 666666666
# Öffnungen von außen (Petlibro-App, Petlibro-Plan) erst nach so vielen Abrufen ohne
# Cloud-Meldung als geschlossen werten.
EXTERNAL_CLOSE_CONFIRM_POLLS = 2
# Zusatzdaten (Fressstatistik, Arbeitsprotokoll) seltener abrufen.
EXTRA_INTERVAL = timedelta(minutes=5)
CLOUD_LOG_LENGTH = 80
CLOSE_RETRIES = 3
CLOSE_RETRY_DELAY_SECONDS = 10.0
# Gerätebefehle (Öffnen/Schließen): Die Cloud antwortet erst, wenn das Gerät fertig ist.
COMMAND_TIMEOUT_SECONDS = 45
# Schließen nach Ablauf der Zeit verschieben, solange die Katze frisst: Das Radar meldet
# einen Besuch erst beim Weggehen; liegt der letzte so kurz zurück, ist sie meist noch da.
PET_QUIET_SECONDS = 90
PET_WAIT_STEP = timedelta(minutes=1)
PET_WAIT_MAX = timedelta(minutes=10)
# Deckel blockiert (Code 2043): so oft im Minutentakt erneut schließen …
BLOCKED_RETRY_DELAY = timedelta(minutes=1)
BLOCKED_MAX_RETRIES = 8
# … danach (und nach Zeitüberschreitungen) mit wachsendem Abstand (Minuten).
CLOSE_RETRY_BACKOFF_MIN = (5, 10, 20, 30)

EVENT_FEED = f"{DOMAIN}_feed"  # data: device_sn, action (opened/closed/failed), plate, source
EVENT_LITTER = f"{DOMAIN}_litter"  # data: device_sn, action (problem/ok/visit), …

STORAGE_VERSION = 1
HISTORY_LENGTH = 30

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

SERVICE_OPEN = "open_plate"
SERVICE_CLOSE = "close"
SERVICE_ROTATE = "rotate_to"
SERVICE_ADD_SCHEDULE = "add_schedule"
SERVICE_UPDATE_SCHEDULE = "update_schedule"
SERVICE_DELETE_SCHEDULE = "delete_schedule"
SERVICE_PLAY_SOUND = "play_sound"

CARD_URL = "/petlibro_pilot/petlibro-pilot-card.js"
LITTER_CARD_URL = "/petlibro_pilot/petlibro-litter-card.js"
