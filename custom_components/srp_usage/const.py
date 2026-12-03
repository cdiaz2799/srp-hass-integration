"""Constants for the SRP Usage integration."""

from datetime import timedelta

DOMAIN = "srp_usage"

CONF_ACCOUNT_ID = "account_id"
CONF_HISTORY_DAYS = "history_days"

DEFAULT_HISTORY_DAYS = 90
MAX_HISTORY_DAYS = 730
DEFAULT_SCAN_INTERVAL = timedelta(hours=3)

# SRP serves at most a limited span per request, so backfills are chunked.
CHUNK_DAYS = 30
# SRP revises recent hours after the fact, so always re-fetch this far back.
REFETCH_HOURS = 48
# Always fetch at least this many days so the "yesterday" sensors are covered.
MIN_RECENT_DAYS = 3

# SRP is in Arizona, which does not observe daylight saving time.
TIMEZONE = "America/Phoenix"

# "total" first; the rest are SRP's time-of-use buckets.
BUCKET_TOTAL = "total"
TOU_BUCKETS = ("on_peak", "off_peak", "shoulder", "super_off_peak")
BUCKETS = (BUCKET_TOTAL, *TOU_BUCKETS)

BUCKET_LABELS = {
    "total": "Total",
    "on_peak": "On-peak",
    "off_peak": "Off-peak",
    "shoulder": "Shoulder",
    "super_off_peak": "Super off-peak",
}
