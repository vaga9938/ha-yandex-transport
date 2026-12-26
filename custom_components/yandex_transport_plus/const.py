"""Integration constants."""

DOMAIN = "yandex_transport_plus"
PENDING_SNAPSHOTS = f"{DOMAIN}.pending_snapshots"
DEFAULT_INTERVAL = 120
MIN_INTERVAL = 60
STALE_SECONDS = 600
MAX_INTERVAL = STALE_SECONDS - 60
