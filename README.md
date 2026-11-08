# Tesserae for Pimoroni Badger

An app for the stock launcher on Pimoroni's e-paper badges that turns the badge into a [Tesserae](https://tesserae.ink) panel. It pairs with your Tesserae server, paints the dashboard bound to it, sleeps between refreshes, and sends the badge's buttons to Tesserae as button wakes.

| Badge | Launcher | Panel | Frame |
|---|---|---|---|
| **Badger 2040 W** | Badger OS | 2.9" 296×128, black and white | 1 bit per pixel, 4736 bytes |
| **Badger 2350** | Badgeware | 2.7" 264×176, four greys | 2 bits per pixel, 11616 bytes |

The badge stays an ordinary badge. Tesserae is one more app in its menu, and the other apps keep working.

## What you need

- A Tesserae server reachable from the badge's Wi-Fi, newer than 0.505.0, which is the first with the `pimoroni_badger_2040_w` and `pimoroni_badger_2350` hardware kinds.
- The badge's stock firmware with Wi-Fi details already filled in, since the app uses the badge's own Wi-Fi settings.

## Install on a Badger 2040 W

1. Connect the badge over USB and open it in [Thonny](https://thonny.org) (or use `mpremote`).
2. Copy `badger2040w/examples/tesserae.py` and `badger2040w/examples/icon-tesserae.png` into `/examples` on the badge.
3. Copy every file in `src/` into `/lib`.
4. Copy `config/tesserae_config.py` to `/tesserae_config.py` and set `SERVER_URL` to your server's address. Wi-Fi stays in the badge's own `WIFI_CONFIG.py`.

With `mpremote`, from this folder:

```sh
mpremote cp badger2040w/examples/tesserae.py badger2040w/examples/icon-tesserae.png :/examples/
mpremote cp src/*.py :/lib/
mpremote cp config/tesserae_config.py :/tesserae_config.py   # then edit SERVER_URL
```

## Install on a Badger 2350

1. Double-tap RESET. The badge appears as a USB disk.
2. Copy the `badger2350/tesserae` folder into `apps/` on the disk, then copy every file in `src/` into that `apps/tesserae` folder beside `__init__.py`.
3. Fill in `WIFI_SSID` and `WIFI_PASSWORD` in `secrets.py` on the disk if they're empty.
4. Copy `config/tesserae_config.py` to the top of the disk, beside `secrets.py`, and set `SERVER_URL` to your server's address.
5. Eject the disk and press RESET.

## Pair

1. On the badge, pick **Tesserae** in the launcher. It shows **Pair this badge** and an id such as `badger_a1b2c3`.
2. In Tesserae, open **Settings → Devices**. The badge is in the **Discovered** strip. Click **Register**.
3. Within 30 seconds the badge picks up its token. Bind a dashboard to it and it paints.

Use the server's IP address in `SERVER_URL`. MicroPython on these boards can't resolve `.local` names. (`TESSERAE_URL` in `secrets.py` or `WIFI_CONFIG.py`, from earlier versions, still works when the config file doesn't set one.)

## Using it

The badge sleeps between refreshes. Tesserae sets how long, in the device's **Sleep interval**. While it sleeps the dashboard stays on the glass, and a dashboard that hasn't changed costs one small request and no repaint.

| Button | Sends | Default action |
|---|---|---|
| A | `left`, key `a` | previous step in the rotation |
| B | `refresh`, key `b` | re-render and repaint now |
| C | `right`, key `c` | next step in the rotation |
| Up | `left`, key `up` | previous step |
| Down | `right`, key `down` | next step |

Each button also sends its own key, so the device's button map in Tesserae can give each one its own dashboard, for example `{"a": "page:Calendar", "c": "page:Weather"}`. To change what a button sends, or turn one off, see [Settings](#settings).

The launcher relaunches Tesserae on every wake until you leave it:

- **Badger 2040 W:** hold A and C together.
- **Badger 2350:** press HOME.

To pair again from scratch, delete `/state/tesserae.json` on the badge, or delete the device in Tesserae. The badge notices a revoked token on its next wake and shows the pairing screen again.

## Settings

Everything about the app's behaviour is in `tesserae_config.py` on the badge. Every setting is optional, the file only needs the ones you change, and reinstalling the app never overwrites it. [`config/tesserae_config.py`](config/tesserae_config.py) lists them all with comments.

| Setting | Default | What it does |
|---|---|---|
| `SERVER_URL` | none | Your Tesserae server, e.g. `http://192.168.1.20:8765`. |
| `NAME` | none | Name suggested on the Register card when you pair. |
| `LINGER_S` | `5` | Seconds the badge stays awake after a refresh on battery, so HOME and quick presses work before it powers off. |
| `STAY_AWAKE_ON_USB` | `True` | On USB power, stay awake between refreshes. The 2040 W can't power off on USB, so it always behaves this way. |
| `LIGHTS` | `"pulse"` | Activity light while the badge works: `"pulse"`, `"steady"` or `"off"`. The 2350's case lights, the 2040 W's front LED. |
| `LIGHT_LEVEL` | `0.6` | Light brightness, 0.0 to 1.0. |
| `BUTTONS` | A left, B refresh, C right, up left, down right | What each button sends. List only the buttons you change; `None` turns one off. |
| `REFRESH` | `"full"` | How a new frame refreshes: `"full"`, `"medium"` or `"fast"`. On the Badger 2350 only full shows the four greys; the faster ones are black and white. |
| `WIFI_TIMEOUT_S` | `30` | Seconds to wait for Wi-Fi before trying again on the next wake. |
| `PAIR_POLL_S` | `30` | Seconds between pairing checks while waiting for Register. |

A value the app can't use keeps its default and is reported once in Tesserae under **Settings → Events**. A syntax error in the file never stops the badge from starting.

How often the badge refreshes isn't in this file: Tesserae sets it per device (**Settings → Devices → the badge → Sleep interval**), so it follows your schedules and quiet hours.

## How it works

The app speaks Tesserae's REST device protocol (see the server's `docs/dev/client-protocol.md`):

1. `POST /api/v1/device/discover` with the badge's MAC address until Register hands back a device token.
2. On each wake: `POST /status` with IP and signal strength, plus battery on the 2350. The reply says how long to sleep.
3. `GET /frame` with the last frame's ETag. A `304` means nothing changed. Otherwise it downloads the packed `.bin` into a preallocated buffer.

Tesserae renders and dithers the dashboard. The badge only rearranges bits:

- **Badger 2040 W.** The badge announces a 128×296 framebuffer turned 90°, so the server turns the 296×128 dashboard a quarter clockwise before packing. PicoGraphics stores the screen column by column (`byte x*16 + y/8`, top pixel in the most significant bit, 1 = white). After that turn, each row of the server's frame is one screen column read bottom to top. Reversing each 16-byte row, and the bits in each byte, lands it exactly. That takes a few milliseconds, against the seconds a whole-frame transpose would cost in MicroPython.
- **Badger 2350.** Badgeware's screen is a 32-bit RGBA buffer. Its SSD1680 driver keeps only the top two bits of `R|G|B`, so the four greys are 0x00, 0x40, 0x80 and 0xFF. Each byte of the 2-bit frame expands to 16 bytes through a 256-entry table, then the app calls the raw `display.update()`. The app doesn't use `badge.update()`, which would dither the frame a second time.

The app brings up Wi-Fi itself with a timeout instead of using the badges' own connect helpers. Those helpers would draw "Connecting…" over the dashboard on every wake (Badger OS) or stop on a press-a-button error screen with the radio on (Badgeware).

## Development

```sh
python -m pytest tests
```

The tests run under CPython with a stand-in for `urequests`. `tests/test_pack.py` also renders through the real `esp32_bw_bin` and `esp32_gray2_bin` renderers from a Tesserae checkout (`../tesserae`, or set `TESSERAE_REPO`). It then reads the pixels back the way each badge's display driver does, so a layout mistake fails here rather than on glass. It's skipped when the checkout isn't there.

To check the files compile for MicroPython: `pip install mpy-cross`, then `mpy-cross src/*.py`.

## Status

**Badger 2350: running on hardware** (Badgeware 1.27.0). It pairs from the Discovered strip, paints the dashboard, and its button presses reach the server. Three things on that firmware differ from Pimoroni's current source, and the app handles all three:

- The pixel fonts are `rom_font.<name>`, not `font.<name>`.
- Each refresh speed has its own waveform, and only the full refresh shows the four greys. The app sets it for every frame (see `REFRESH`).
- MicroPython's `requests` sends `Host` without the port, so the server's render URL loses it too. The app fetches the render from the configured server address instead.

Still to confirm: that the four greys show as an even black-to-white ramp. If two look swapped, change `GRAY4_TO_CHANNEL` in `src/tesserae_pack.py`.

**Badger 2040 W: not yet run on hardware.** The frame layout is checked in `tests/test_pack.py` against the server's renderer and PicoGraphics' 1-bit pen (badger2040 `f2b3dbc`).

## Licence

AGPL-3.0, like the Tesserae server.
