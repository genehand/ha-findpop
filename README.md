# FindPop for Home Assistant

A custom integration for [FindPop](https://findpop.net/) (KBD) CL441 LED curtain lights
using the local HTTP interface. No account, no cloud, local polling.

<!-- ha-marketplace:exclude-start -->

## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=genehand&repository=ha-findpop&category=integration)

### Marketplace

Home Assistant 2026.11 and later has the Marketplace built in. Open the badge above,
or add `genehand/ha-findpop` as a custom repository in **Settings** → **Devices &
services** → **Marketplace**, and install **FindPop** from there. The integration
appears in **Settings** → **Devices & services** without a restart.

<!-- ha-marketplace:exclude-end -->

## Setup

1. Set the light up in the FINDPOP app and connect it to Wi-Fi (not just Bluetooth).
2. Reserve its IP address in your router's DHCP settings — the light has no mDNS.
3. In Home Assistant, **Settings** → **Devices & services** → **Add integration** →
   **FindPop**, and enter the IP address.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=findpop)

The unique ID is the light's MAC address, read from its UDP discovery reply, so the
config entry survives an IP address change. If the light does not answer discovery,
the host is used instead.

## Entities

One device is created, with one entity:

| Entity | Features |
|---|---|
| `light.<name>` | On/off, brightness, RGB color, effects |

Brightness is the device's 0-100 scale, scaled to Home Assistant's 0-255. Color uses
the vendor app's `changeColorFormat` template; the opaque `c` blob in it is what makes
the strip actually paint.

## Effects

The device is a frame sink, not an effect engine: it has no effect list to read back
and its only built-in patterns are addressed by an opaque index. So the effects the
`light` offers are the vendor app's own example effects, vendored in
`custom_components/findpop/effects.json` — 17 of them, drawn for the 21x21 CL441
curtain. On a device that reports a different LED count the effect list is withheld,
because a mask of the wrong size would light the wrong LEDs.

Selecting an effect pushes its whole animation as one `/setD?` packet — 1-bit masks
with a colour slot list (56 bytes per frame), or RGB24 frames (1323 bytes each). The
device paces frames itself at roughly **45 ms per frame** and repeats them forever;
neither `ns` nor `dl` changes that, and masks and RGB24 frames run at the same rate
(measured on fw 2.1.13: a 44-frame RGB24 loop and a 21-frame mask sweep both take
about a second).

The vendor app gets ~90 ms per frame by streaming one frame per request, so each
vendored effect sends every frame **twice** (`frame_repeat=2`) and matches that pacing
in a single packet — Christmas is 44 frames but 88 sent, about 4 s per loop. Repeats
are real frames on the wire, so the two longest RGB24 effects (Duck, Frog) keep one
and therefore play about twice as fast as the app.

- **Brightness works on top of an effect** — the device dims frames.
- **A color command stops the effect**: the integration cancels it first, since the
  device ignores color commands in effect mode.
- **Turning off stops the effect** rather than pausing it, so the light does not come
  back with frames streaming on the next turn-on.
- **The playing effect is optimistic state.** The device reports neither which effect
  is running nor reliably that frames are (a mask effect leaves the slot color in
  `hexColor`, an RGB one leaves it empty), so after a restart — or after the vendor
  app changes anything — Home Assistant shows no effect until you pick one again.

`effects.json` is generated from the vendor's public pattern catalogue
(`https://cloud2.findpop.net/source.json`) by `scripts/build_effects.py`, which keeps
the 21x21 entries that carry exactly one frame container of a type the device renders.
Re-run it to refresh:

```bash
python3 scripts/build_effects.py            # fetch and rewrite effects.json
python3 scripts/build_effects.py --catalogue source.json   # rerun offline
```

## Troubleshooting

- **The device is not found.** Discovery is a UDP broadcast, which some networks and
  virtual machines block. The config flow accepts the host directly, so enter the IP
  address from your router's client list.
- **The light stopped responding after a DHCP lease change.** Give it a reservation,
  then delete and re-add the integration. The unique ID follows the MAC address, so
  discovery finds the new address if the light answers the broadcast.
- **The color does not change while an effect runs.** The device ignores color
  commands in effect mode. Home Assistant cancels its own effects first, so this only
  bites for an effect started in the FINDPOP app: stop it there, or pick a color
  twice.

## Known limitations

- The light reports no color while an RGB effect runs, so `rgb_color` is empty then;
  a mask effect reports its slot color instead. Neither says which effect is playing.
- Effects cannot run faster than the device's own frame rate (~45 ms per frame), and
  the firmware ignores the per-frame timing fields, so speed is not adjustable.
- A `POST /kbd` body over **200 KiB** is dropped with a `200 OK` and nothing happens.
  At 1323 bytes per frame that caps an RGB24 effect at about 115 frames, which is why
  stretching one with `frame_repeat` can push it over the edge and silently do
  nothing. The vendored effects are checked against the limit by their generator.
- Mask effects take their colour from a slot whose row set covers the panel, like the
  colour path (`[0, 1, 2]`). With a narrower slot the device falls back to its own
  palette, so the app's own masks animate through colours its data does not name.
- One platform is created: a single `light` entity. Sensors (mic sensitivity, uptime),
  diagnostics, and discovery are follow-up work.
- The protocol is implemented for the CL441 on firmware 2.1.13. Other FindPop/KBD
  lights speak the same command interface and are expected to work, but only the
  CL441 has been tested.

## Requirements

- Home Assistant **2026.10.0** or newer. The config flow
  uses [probatio](https://pypi.org/project/probatio/), which Home Assistant bundles
  since that release.

## Development

The repository is the source of truth: the integration, its tests, and its brand
images all live here.

| Path | Contents |
|---|---|
| `custom_components/findpop/` | The integration, exactly what the Marketplace installs |
| `custom_components/findpop/effects.json` | The vendored effect catalogue, generated — do not edit by hand |
| `scripts/build_effects.py` | Regenerates `effects.json` from the vendor's pattern catalogue |
| `tests/` | The test suite, run against Home Assistant through `pytest-homeassistant-custom-component` |
| `scripts/brand_images.py` | Regenerates `custom_components/findpop/brand/` |
| `.github/workflows/` | hassfest, the HACS action, ruff, mypy, and the tests |

```bash
uv venv --python 3.14
uv pip install -r requirements_test.txt ruff mypy pytest-cov
.venv/bin/python -m pytest -q --cov=custom_components.findpop --cov-report term-missing
.venv/bin/ruff check custom_components tests
.venv/bin/ruff format --check custom_components tests
.venv/bin/mypy custom_components/findpop
```

The tests mock `aiofindpop`, so no hardware is needed. Status: 37 tests, 100 % line
coverage, hassfest clean, ruff and mypy (strict) clean.

### Releases

The version in `manifest.json` is the version the Marketplace installs, so it has to
match the tag of the GitHub release:

1. Bump `version` in `custom_components/findpop/manifest.json`.
2. Raise `requirements_test.txt` and `homeassistant` in `hacs.json` together when the
   integration needs a newer Home Assistant.
3. Publish a release whose tag is that version. Pre-releases are only offered to users
   who turn them on.