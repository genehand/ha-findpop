"""Tests for the FindPop integration."""

from typing import Any

from aiofindpop import FindPopInfo

#: Documentation values only: a locally administered MAC (02:...) and a
#: TEST-NET-1 address (RFC 5737) that can never reach a real device.
MOCK_MAC = "02:00:00:00:00:01"
MOCK_HOST = "192.0.2.10"

#: The state a CL441 curtain light reports from ``/getinfo?``.
MOCK_RAW_DATA: dict[str, Any] = {
    "code": 11,
    "ssid": "HomeNet",
    "ip": MOCK_HOST,
    "leds": [441],
    "model": [2, 0],
    "brightness": 50,
    "sens": 70,
    "power": 0,
    "hexColor": "#1e90ff",
    "mirror": 1,
    "rR": 1,
    "wr": -1,
    "runT": 84906449,
    "onT": 480,
    "offT": 480,
    "version": "2.1.13",
    "heap1": 56367,
    "heap2": 4035919,
    "sv": 20,
    "name": "Curtain",
    "mqtt_connected": False,
    "check_sum": "7e3cf08dc456611abb93c36daba98a58",
    "cs": 1,
}


def get_info(**overrides: Any) -> FindPopInfo:
    """Return a device state snapshot, with optional field overrides."""
    return FindPopInfo({**MOCK_RAW_DATA, **overrides})
