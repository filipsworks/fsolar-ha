"""Constants for the Felicity Solar integration."""

DOMAIN = "felicity_solar"

# The device pushes a new sample every 300 s (reportFreq), so polling faster
# only burns API calls.
DEFAULT_SCAN_INTERVAL_MINUTES = 5
MIN_SCAN_INTERVAL_MINUTES = 1
MAX_SCAN_INTERVAL_MINUTES = 60

MANUFACTURER = "Felicity Solar"
