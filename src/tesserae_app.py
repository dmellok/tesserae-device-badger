# The wake cycle shared by both badges. A board object supplies the hardware
# (see badger2040w/tesserae.py and badger2350/tesserae/__init__.py for the two
# implementations); everything protocol-shaped lives in tesserae_core.
#
# Board interface:
#   kind, id_prefix, panel_w, panel_h (dashboard), native_w, native_h,
#   rotation (framebuffer the .bin is packed for), gamut, state_path,
#   server_url, name, config_file
#   cfg                         settings dict (tesserae_settings.load), optional
#   config_problems             list of ignored settings, optional
#   frame_bytes                 size of the .bin frame
#   wake_button()               -> (name, key) | None, the button that woke us
#   poll_button()               -> (name, key) | None, pressed while awake
#   connect_wifi(timeout_s)     -> True / False
#   mac_bytes(), ip(), rssi()
#   status_fields()             -> dict (battery etc.)
#   paint(buf)                  converts + refreshes the panel
#   message(title, lines)       full-screen text notice (pairing, errors)
#   sleep(seconds)              deep sleep; returns only on USB power

import time
import gc

import tesserae_core as core
import tesserae_settings

DEFAULT_SLEEP_S = 900
PAIR_AWAKE_S = 600         # stay awake ~10 minutes waiting for the Register click
MIN_SLEEP_S = 60
MAX_SLEEP_S = 7 * 24 * 3600


def _sleep_seconds(resp, fallback):
    for value in (resp.get("next_poll_s"),
                  (resp.get("config") or {}).get("sleep_interval_s")):
        try:
            if value is not None:
                return max(MIN_SLEEP_S, min(MAX_SLEEP_S, int(value)))
        except (TypeError, ValueError):
            pass
    return fallback


class App:
    def __init__(self, board):
        self.board = board
        self.state = core.State(board.state_path)
        self.buf = bytearray(board.frame_bytes)
        self.client = None
        self.showing_frame = bool(self.state.get("etag"))
        cfg = getattr(board, "cfg", None)
        self.cfg = cfg if cfg else tesserae_settings.validate({})[0]
        self.config_problems = list(getattr(board, "config_problems", None) or [])

    def _client(self):
        if self.client is None:
            raw = self.board.mac_bytes()
            self.client = core.Client(
                self.board.server_url,
                self.state,
                kind=self.board.kind,
                device_id=core.default_device_id(self.board.id_prefix, raw),
                mac=core.mac_string(raw),
                # The framebuffer the server packs for, plus the turn from it
                # to the dashboard (docs/dev/client-protocol.md, `rotation`).
                panel_w=self.board.native_w,
                panel_h=self.board.native_h,
                rotation=self.board.rotation,
                gamut=self.board.gamut,
                name=self.board.name,
            )
        return self.client

    def _notice(self, title, lines):
        self.board.message(title, lines)
        self.showing_frame = False
        # A notice replaced the frame on glass, so the cached etag no longer
        # describes what's showing: the next poll must fetch a full frame.
        self.state.set("etag", None)
        self.state.save()

    # One wake. Returns the number of seconds to sleep.
    def cycle(self, button=None):
        b = self.board
        if not b.server_url:
            self._notice("Tesserae", ["No server set.",
                                      "Set SERVER_URL in tesserae_config.py",
                                      "e.g. http://192.168.1.20:8765"])
            return MAX_SLEEP_S

        if not b.connect_wifi(self.cfg["WIFI_TIMEOUT_S"]):
            if not self.showing_frame:
                self._notice("Tesserae", ["Wi-Fi didn't connect.",
                                          "Check " + b.config_file,
                                          "Retrying in 5 minutes."])
            return 300

        c = self._client()
        if not c.paired:
            return self._pair(c)

        fallback = self.state.get("sleep_s") or DEFAULT_SLEEP_S
        fields = {"ip": b.ip(), "rssi": b.rssi(), "model": b.kind}
        fields.update(b.status_fields())
        try:
            resp = c.post_status(fields)
        except Exception as e:  # network blip: still try the frame
            resp = {}
            c.last_error = "status: %s" % e
        sleep_s = _sleep_seconds(resp, fallback)
        self.state.set("sleep_s", sleep_s)
        if not c.paired:  # status said the token is gone
            return self._pair(c)
        if self.config_problems:
            # Once per boot: a typo in tesserae_config.py shows up in
            # Settings -> Events instead of failing silently.
            c.log("tesserae_config.py: " + "; ".join(self.config_problems), "warning")
            self.config_problems = []

        name, key = button if button else (None, None)
        gc.collect()
        try:
            result = c.fetch_frame(self.buf, button=name, button_key=key,
                                   force=(name == "refresh") or not self.showing_frame)
        except Exception as e:
            result = core.ERROR
            c.last_error = "frame: %s" % e

        if result == core.NEW_FRAME:
            b.paint(self.buf)
            self.showing_frame = True
        elif result == core.NO_FRAME:
            self._notice("Tesserae", ["Paired as " + c.device_id + ".",
                                      "Bind a dashboard to it in",
                                      "Settings -> Devices."])
        elif result == core.UNPAIRED:
            return self._pair(c)
        elif result == core.ERROR:
            if not self.showing_frame:
                self._notice("Tesserae", ["Couldn't load the frame:",
                                          str(c.last_error)[:40],
                                          "Retrying later."])
            c.log("badge frame error: %s" % c.last_error, "error")
        self.state.save()
        return sleep_s

    def _pair(self, c):
        shown = False
        poll_s = self.cfg["PAIR_POLL_S"]
        for _ in range(max(1, PAIR_AWAKE_S // poll_s)):
            c.last_error = None
            try:
                if c.discover():
                    return 1  # straight into the first real cycle
            except Exception as e:
                c.last_error = "discover: %s" % e
            if c.last_error and "HTTP" in c.last_error:
                self._notice("Tesserae", ["Server refused pairing:",
                                          c.last_error, b_short(self.board.server_url)])
                return 300
            if not shown:
                # Painted once: e-ink holds it while we keep polling.
                self._notice("Pair this badge", [
                    "In Tesserae open Settings ->",
                    "Devices and click Register on",
                    c.device_id,
                ])
                shown = True
            time.sleep(poll_s)
        return 600

    def run_forever(self):
        button = self.board.wake_button()
        while True:
            seconds = self.cycle(button)
            if seconds <= 1:
                button = None
                continue
            # Battery: this powers off and the launcher relaunches the app on
            # the next timer or button wake. USB: it returns on a button press
            # or when the alarm fires, and we go round again.
            self.board.sleep(seconds)
            button = self.board.poll_button()


def b_short(url):
    return url if len(url) <= 40 else url[:37] + "..."
