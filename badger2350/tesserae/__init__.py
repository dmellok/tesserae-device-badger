# Tesserae for Badger 2350 (Badgeware).
#
# Install: double-tap RESET for the USB disk, copy this whole `tesserae`
# folder (with the tesserae_*.py modules from src/ beside this file) into
# apps/. Wi-Fi comes from secrets.py; the server and everything else from an
# optional tesserae_config.py at the top of the disk, beside secrets.py (see
# config/tesserae_config.py). Pick "Tesserae" in the menu; Badgeware
# relaunches it on every timer or button wake until you press HOME.
#
# `badge`, `display`, `screen`, `color`, `shape`, `rtc` and `run` are builtins
# that Badgeware injects before the app is imported.

import builtins
import time

import powman
import secrets

import tesserae_settings
import tesserae_net as net
import tesserae_pack as pack
from tesserae_app import App
from tesserae_lights import Activity

# The disk Badgeware shows over USB is /system, so this sits beside secrets.py.
CONFIG_PATH = "/system/tesserae_config.py"

PINS = {
    "a": BUTTON_A,          # noqa: F821
    "b": BUTTON_B,          # noqa: F821
    "c": BUTTON_C,          # noqa: F821
    "up": BUTTON_UP,        # noqa: F821
    "down": BUTTON_DOWN,    # noqa: F821
}
WAKE_KEYS = {
    powman.WAKE_BUTTON_A: "a",
    powman.WAKE_BUTTON_B: "b",
    powman.WAKE_BUTTON_C: "c",
    powman.WAKE_BUTTON_UP: "up",
    powman.WAKE_BUTTON_DOWN: "down",
}

# display.speed() values. On Badgeware 1.27 each picks its own waveform and
# only the full one drives the four greys; faster ones render black and white.
SPEEDS = {"full": 0, "medium": 2, "fast": 3}

# The PCF85063A alarm matches hour:minute:second, so it can't reach a full
# day ahead.
MAX_ALARM_S = 23 * 3600 + 59 * 60


def _font(name):
    # Badgeware 1.27 ships its pixel fonts as `rom_font.<name>`; newer
    # builds expose them as `font.<name>`. Fall back to loading the file.
    for ns in ("rom_font", "font"):
        try:
            f = getattr(globals().get(ns) or getattr(builtins, ns, None), name, None)
        except Exception:
            f = None
        if f is not None:
            return f
    try:
        return font.load("/system/assets/fonts/%s.ppf" % name)  # noqa: F821
    except Exception:
        return None


class Board:
    kind = "pimoroni_badger_2350"
    id_prefix = "badger"
    panel_w = pack.BADGER2350_W   # 264
    panel_h = pack.BADGER2350_H   # 176
    native_w = pack.BADGER2350_W
    native_h = pack.BADGER2350_H
    rotation = 0
    gamut = "gray_4"
    frame_bytes = pack.BADGER2350_FRAME_BYTES
    state_path = "/state/tesserae.json"
    config_file = "tesserae_config.py"

    def __init__(self):
        self.cfg, self.config_problems = tesserae_settings.load(CONFIG_PATH, fallback=secrets)
        self.server_url = self.cfg["SERVER_URL"]
        self.name = self.cfg["NAME"]
        # Buttons the config leaves on, as (pin, action name, key).
        self.buttons = [(PINS[k], action, k) for k, action in self.cfg["BUTTONS"].items()
                        if action and k in PINS]
        self._pending = None
        self.activity = Activity(badge.caselights, self.cfg["LIGHTS"], self.cfg["LIGHT_LEVEL"])  # noqa: F821
        self.activity.busy(True)
        self.fb = memoryview(display)  # noqa: F821  RGBA, 4 bytes/px
        display.blocking(True)  # noqa: F821
        try:
            import os
            os.mkdir("/state")
        except OSError:
            pass

    def _press(self, key):
        action = self.cfg["BUTTONS"].get(key)
        return (action, key) if action else None

    def wake_button(self):
        key = WAKE_KEYS.get(badge.wake_reason())  # noqa: F821
        return self._press(key) if key else None

    def poll_button(self):
        if self._pending is not None:
            pressed, self._pending = self._pending, None
            return pressed
        return self._scan()

    def _scan(self):
        badge.poll()  # noqa: F821
        for pin, action, key in self.buttons:
            if badge.pressed(pin):  # noqa: F821
                return (action, key)
        return None

    def connect_wifi(self, timeout_s):
        # REGION in Badgeware's secrets.py is a menu label ("eu", "us", ...),
        # not the ISO code rp2.country() takes, so leave the radio's country
        # to the firmware default.
        return net.connect(getattr(secrets, "WIFI_SSID", None),
                           getattr(secrets, "WIFI_PASSWORD", None),
                           None, timeout_s)

    def mac_bytes(self):
        return net.mac_bytes()

    def ip(self):
        return net.ip()

    def rssi(self):
        return net.rssi()

    def status_fields(self):
        out = {"panel_w": self.panel_w, "panel_h": self.panel_h}
        try:
            out["battery_mv"] = int(badge.battery_voltage() * 1000)  # noqa: F821
            out["battery_pct"] = badge.battery_level()  # noqa: F821
            out["power_plugged"] = bool(badge.usb_connected())  # noqa: F821
        except Exception:
            pass
        return out

    def _speed(self, mode):
        try:
            display.speed(SPEEDS[mode])  # noqa: F821
        except Exception:
            pass

    def paint(self, buf):
        pack.badger2350_from_bin(buf, self.fb)
        # Set the waveform every time: the menu leaves the panel on a fast
        # one-bit one, which would flatten the greys.
        self._speed(self.cfg["REFRESH"])
        # Raw display.update(): badge.update() would dither the frame again
        # and clear the screen buffer afterwards.
        display.update()  # noqa: F821

    def message(self, title, lines):
        screen.pen = color.white  # noqa: F821
        screen.clear()  # noqa: F821
        screen.pen = color.black  # noqa: F821
        screen.shape(shape.rectangle(0, 0, self.panel_w, 24))  # noqa: F821
        screen.pen = color.white  # noqa: F821
        title_font = _font("winds")
        if title_font is not None:
            screen.font = title_font  # noqa: F821
        screen.text(title, 8, 4)  # noqa: F821
        screen.pen = color.black  # noqa: F821
        body_font = _font("sins")
        if body_font is not None:
            screen.font = body_font  # noqa: F821
        y = 34
        for line in lines:
            screen.text(str(line), 8, y)  # noqa: F821
            y += 18
        self._speed("medium")  # text only, no greys needed
        display.update()  # noqa: F821

    def sleep(self, seconds):
        """Wait for the next refresh. Returns early on a button press (the
        press is handed to poll_button). Powers off after the linger window
        unless STAY_AWAKE_ON_USB applies; main.py then relaunches the app on
        the alarm or a button wake."""
        self.activity.busy(False)
        start = time.ticks_ms()
        total_ms = int(seconds) * 1000
        linger_ms = self.cfg["LINGER_S"] * 1000
        while True:
            pressed = self._scan()
            if pressed is not None:
                self._pending = pressed
                self.activity.busy(True)
                return
            elapsed = time.ticks_diff(time.ticks_ms(), start)
            if elapsed >= total_ms:
                self.activity.busy(True)
                return
            awake_on_usb = self.cfg["STAY_AWAKE_ON_USB"] and badge.usb_connected()  # noqa: F821
            if elapsed >= linger_ms and not awake_on_usb:
                remaining = (total_ms - elapsed) // 1000
                rtc.set_alarm(seconds=max(60, min(MAX_ALARM_S, remaining)))  # noqa: F821
                badge.sleep()  # noqa: F821  does not return
            time.sleep_ms(50)


_app = None


def on_exit():
    # HOME pressed: don't leave an alarm that would relaunch us.
    try:
        rtc.clear_alarm()  # noqa: F821
        badge.caselights(0)  # noqa: F821
    except Exception:
        pass


def update():
    global _app
    if _app is None:
        _app = App(Board())
    _app.run_forever()


run(update)  # noqa: F821
