# Tesserae for Badger 2040 W (Badger OS).
#
# Install: copy this file and icon-tesserae.png into /examples, and the
# tesserae_*.py modules from src/ into /lib. Wi-Fi comes from WIFI_CONFIG.py;
# the server and everything else from an optional /tesserae_config.py (see
# config/tesserae_config.py; TESSERAE_URL in WIFI_CONFIG.py also works). Pick
# "tesserae" in the launcher; Badger OS relaunches it on every timer or button
# wake until you hold A + C to go back to the launcher.

import time

import badger2040

import tesserae_settings
import tesserae_net as net
import tesserae_pack as pack
from tesserae_app import App
from tesserae_lights import Activity

try:
    import WIFI_CONFIG as wifi_cfg
except ImportError:
    wifi_cfg = None

CONFIG_PATH = "/tesserae_config.py"

PINS = {
    "a": badger2040.BUTTON_A,
    "b": badger2040.BUTTON_B,
    "c": badger2040.BUTTON_C,
    "up": badger2040.BUTTON_UP,
    "down": badger2040.BUTTON_DOWN,
}


class Board:
    kind = "pimoroni_badger_2040_w"
    id_prefix = "badger"
    panel_w = badger2040.WIDTH    # 296
    panel_h = badger2040.HEIGHT   # 128
    # The server packs a 128x296 portrait buffer (the dashboard turned a
    # quarter clockwise), which tesserae_pack reorders into PicoGraphics'
    # column-major layout. Declaring it here, with rotation 90, keeps the
    # server from recording 296x128 as the native buffer.
    native_w = 128
    native_h = 296
    rotation = 90
    gamut = "mono"
    frame_bytes = pack.BADGER2040_FRAME_BYTES
    state_path = "/state/tesserae.json"
    config_file = "tesserae_config.py"

    def __init__(self):
        self.cfg, self.config_problems = tesserae_settings.load(CONFIG_PATH, fallback=wifi_cfg)
        self.server_url = self.cfg["SERVER_URL"]
        self.name = self.cfg["NAME"]
        self.buttons = [(PINS[k], action, k) for k, action in self.cfg["BUTTONS"].items()
                        if action and k in PINS]
        self._pending = None
        self.display = badger2040.Badger2040()
        self.fb = memoryview(self.display.display)
        self.activity = Activity(lambda v: self.display.led(int(v * 255)),
                                 self.cfg["LIGHTS"], self.cfg["LIGHT_LEVEL"])
        self.activity.busy(True)
        try:
            import os
            os.mkdir("/state")
        except OSError:
            pass

    def wake_button(self):
        for pin, action, key in self.buttons:
            if badger2040.pressed_to_wake(pin):
                return (action, key)
        return None

    def poll_button(self):
        if self._pending is not None:
            pressed, self._pending = self._pending, None
            return pressed
        return self._scan()

    def _scan(self):
        for pin, action, key in self.buttons:
            if self.display.pressed(pin):
                return (action, key)
        return None

    def connect_wifi(self, timeout_s):
        if wifi_cfg is None:
            return False
        return net.connect(getattr(wifi_cfg, "SSID", None), getattr(wifi_cfg, "PSK", None),
                           getattr(wifi_cfg, "COUNTRY", None), timeout_s)

    def mac_bytes(self):
        return net.mac_bytes()

    def ip(self):
        return net.ip()

    def rssi(self):
        return net.rssi()

    def status_fields(self):
        # Badger OS has no battery reading on the 2040 W (badger_os stubs it).
        return {"panel_w": self.panel_w, "panel_h": self.panel_h}

    def paint(self, buf):
        pack.badger2040_from_bin(buf, self.fb)
        self.display.set_update_speed({"full": badger2040.UPDATE_NORMAL,
                                       "medium": badger2040.UPDATE_MEDIUM,
                                       "fast": badger2040.UPDATE_FAST}[self.cfg["REFRESH"]])
        self.display.update()

    def message(self, title, lines):
        d = self.display
        d.set_update_speed(badger2040.UPDATE_MEDIUM)
        d.set_pen(15)
        d.clear()
        d.set_pen(0)
        d.rectangle(0, 0, self.panel_w, 22)
        d.set_pen(15)
        d.set_font("bitmap8")
        d.text(title, 6, 4, self.panel_w - 12, 2)
        d.set_pen(0)
        y = 32
        for line in lines:
            d.text(str(line), 6, y, self.panel_w - 12, 2 if len(str(line)) <= 22 else 1)
            y += 22 if len(str(line)) <= 22 else 14
        d.update()

    def sleep(self, seconds):
        """Linger for buttons, then sleep_for (whole minutes). On battery
        sleep_for powers the badge off and Badger OS relaunches the app on
        the alarm or a button; on USB the board can't power off, so it
        returns at the alarm or on a press, which is STAY_AWAKE_ON_USB's
        behaviour either way."""
        self.activity.busy(False)
        deadline = time.ticks_add(time.ticks_ms(), self.cfg["LINGER_S"] * 1000)
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            pressed = self._scan()
            if pressed is not None:
                self._pending = pressed
                self.activity.busy(True)
                return
            time.sleep_ms(50)
        badger2040.sleep_for(max(1, (seconds + 30) // 60))
        self.activity.busy(True)


App(Board()).run_forever()
