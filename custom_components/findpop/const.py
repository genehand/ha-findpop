"""Constants for the FindPop integration."""

from datetime import timedelta

DOMAIN = "findpop"
MANUFACTURER = "FindPop"

# The device has no push channel, so a light that is changed in the vendor app is
# only noticed on the next poll. ``/getinfo?`` answers in about 90 ms on a LAN, so
# polling is cheap; commands issued from Home Assistant trigger an extra refresh.
SCAN_INTERVAL = timedelta(seconds=30)

# How long to wait for the UDP discovery reply that carries the MAC address.
DISCOVERY_TIMEOUT = 2.0
