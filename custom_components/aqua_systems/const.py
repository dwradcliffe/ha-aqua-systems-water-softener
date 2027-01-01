"""Constants for the Aqua Systems integration."""

from datetime import timedelta

DOMAIN = "aqua_systems"
MANUFACTURER = "Aqua Systems"

# How often the cloud's last-reported state is polled.
POLL_INTERVAL = timedelta(minutes=5)
# Ask the valve to report again if it has been quiet on MQTT for this long.
LIVE_STALE_AFTER = timedelta(minutes=10)
# How often diagnostics and daily usage are requested from the valve.
DETAILS_INTERVAL = timedelta(hours=6)
# Usage arrives as a burst of messages; it is complete after this much quiet.
USAGE_SETTLE_SECONDS = 5
