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
`light` offers are the FINDPOP app's built-in library, vendored in
`custom_components/findpop/effects.json` — **139 effects** (130 drawn as 1-bit masks, 8 as
RGB24, one that mixes both), downscaled to the 21x21 CL441 curtain. On a device that
reports a different LED count the effect list is withheld, because a mask of the wrong
size would light the wrong LEDs.

An effect is a **stack of layers**, and each layer is a frame animation plus its own
device-side colour program. The masks give the shapes and the programs (the `c` array of
the packet) paint the colour, which is why CountDown counts down in changing colours and
PartyHat's cone is pink over an orange band instead of one flat hue. Wreath is the stack
that shows why layers matter: its first layer is the green ring and its second the red
bow, and a packet with only the first draws a ring with no bow. Lollipop is a candy plus a
stick, the US flag three colour bands.

The effect is sent with an **empty** colour slot list (`e.c = []`), which is what the app
sends and what lets the programs paint: a slot list of our own overrides them, and one
all-panel white slot played PartyHat — and every other static-palette effect — white.
RGB24 layers carry their colour per pixel and need no program.

Selecting an effect pushes its whole animation as one `/setD?` packet: one frame
container per layer, 1-bit masks (56 bytes per frame) or RGB24 frames (1323 bytes each).
The device loops it forever and takes its pace from each container's third byte, the
**frame hold**, at roughly 23 ms per unit: a hold of 2 is about 50 ms per frame and 4
about 95 ms, for both mask and RGB24 frames (measured on fw 2.1.13). Neither `ns` nor
`dl` changes that.

Each vendored effect keeps the frame count and hold the app plays it with, so it
replays at the app's speed: CountDown is 108 frames at hold 2, about 5 seconds per
loop. Nothing is repeated on the wire, because a repeat costs the container's 255-frame
count and the 200 KiB body while the hold stretches the same frames for free. An effect
with more than 255 frames is subsampled with a compensating hold, which keeps the
duration.

- **Brightness works on top of an effect** — the device dims frames.
- **A color command stops the effect**: the integration cancels it first, since the
  device ignores color commands in effect mode.
- **Turning off stops the effect** rather than pausing it, so the light does not come
  back with frames streaming on the next turn-on.
- **The playing effect is optimistic state.** The device reports neither which effect
  is running nor reliably that frames are (a mask effect leaves the slot color in
  `hexColor`, an RGB one leaves it empty), so after a restart — or after the vendor
  app changes anything — Home Assistant shows no effect until you pick one again.

`effects.json` is generated from the app's own library, which ships inside the vendor
bundle: `scripts/build_bundled_effects.py` reads the effect literals out of `out.js`
(the Hermes bundle extracted from the APK), keeps the square assets, area-averages
40x40 and 30x30 ones down to 21x21, and carries each effect's hold and colour program:

```bash
python3 scripts/build_bundled_effects.py            # ../findpop-rea/out.js -> effects.json
python3 scripts/build_bundled_effects.py --bundle /path/to/out.js
```

`scripts/build_effects.py` is the optional half: it downloads the vendor's *cloud*
catalogue (`https://cloud2.findpop.net/source.json`), which is a separate, smaller set
(17 effects, 21x21) that the app only offers after you download an effect. Those are
previews rather than the full-rate assets, so they replay close to — not identical to —
the app, and they carry no colour program. It writes `scripts/downloaded_effects.json`
by default; point `--out` at the shipped file to use that set instead:

```bash
python3 scripts/build_effects.py                          # fetch the cloud catalogue
python3 scripts/build_effects.py --out custom_components/findpop/effects.json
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
- Effects cannot run faster than the device's own frame rate (~50 ms per frame at the
  vendored hold of 2), and the firmware ignores the per-frame timing fields, so speed
  is not adjustable from Home Assistant.
- A `POST /kbd` body over **200 KiB** is dropped with a `200 OK` and nothing happens.
  At 1323 bytes per frame that caps an RGB24 effect at about 115 frames. A frame
  container also counts its frames in a single byte, so no effect can send more than
  **255 frames**. The vendored effects are checked against both limits by their
  generator, and none of them repeats frames, so neither limit is close.
- Mask effects are sent with an empty colour slot list so their own colour program
  paints; the device falls back to a flat colour only if a slot names one. A slot whose
  row set does not cover the panel (`[0, 1, 2]`, like the colour path) is ignored, which
  is why the app's diyParam slots (rows `[0,1,4]`, `[0,2]`) are not used here.
- One platform is created: a single `light` entity. Sensors (mic sensitivity, uptime),
  diagnostics, and discovery are follow-up work.
- The protocol is implemented for the CL441 on firmware 2.1.13. Other FindPop/KBD
  lights speak the same command interface and are expected to work, but only the
  CL441 has been tested.

## Requirements

- Home Assistant **2026.10.0** or newer.

## Development

| Path | Contents |
|---|---|
| `custom_components/findpop/` | The integration, exactly what the Marketplace installs |
| `custom_components/findpop/effects.json` | The vendored effect catalogue, generated — do not edit by hand |
| `scripts/build_bundled_effects.py` | Regenerates `effects.json` from the app's bundled library |
| `scripts/build_effects.py` | Regenerates `effects.json` from the downloadable cloud catalogue |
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

The tests mock `aiofindpop`, so no hardware is needed. Status: 46 tests, 100 % line
coverage, hassfest clean, ruff and mypy (strict) clean.

### Releases

The version in `manifest.json` is the version the Marketplace installs, so it has to
match the tag of the GitHub release:

1. Bump `version` in `custom_components/findpop/manifest.json`.
2. Raise `requirements_test.txt` and `homeassistant` in `hacs.json` together when the
   integration needs a newer Home Assistant.
3. Publish a release whose tag is that version. Pre-releases are only offered to users
   who turn them on.