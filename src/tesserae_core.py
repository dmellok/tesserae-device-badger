# Tesserae REST client core for MicroPython badges.
#
# Board-independent: no display, button or sleep imports live here. The
# per-launcher shims (badger2040w/, badger2350/) own the hardware and call
# into Client for the wire protocol, which follows docs/dev/client-protocol.md
# in the tesserae repo:
#
#   1. POST /api/v1/device/discover until the admin clicks Register and the
#      MAC match hands back a device token.
#   2. GET  /api/v1/device/<id>/frame (If-None-Match) -> envelope -> download
#      the packed .bin into a preallocated buffer.
#   3. POST /api/v1/device/<id>/status with battery / rssi / ip; the response
#      carries next_poll_s and config.

import json
import gc

try:
    import urequests as requests
except ImportError:  # newer MicroPython builds ship it as `requests`
    import requests

FW_VERSION = "0.1.0"

# Statuses run() hands back to the shim, so it can decide what to paint.
NEW_FRAME = "new"
UNCHANGED = "unchanged"
NO_FRAME = "no_frame"
UNPAIRED = "unpaired"
ERROR = "error"


def _quote(value):
    # Minimal percent-encoding for query values (button names and ids are
    # already [a-z0-9_-], but stay safe).
    out = []
    for ch in str(value):
        if ch.isalpha() or ch.isdigit() or ch in "-_.~":
            out.append(ch)
        else:
            for b in ch.encode("utf-8"):
                out.append("%%%02X" % b)
    return "".join(out)


def _split_url(url):
    """'http://h:1/p?q' -> ('http', 'h', '1', '/p?q'). No urllib on MicroPython."""
    scheme, _, rest = url.partition("://")
    hostport, slash, path = rest.partition("/")
    host, _, port = hostport.partition(":")
    return scheme, host, port, slash + path


def frame_url(server, url):
    """Point a render URL back at the configured server.

    MicroPython's requests sends ``Host`` without the port, and Tesserae
    builds the render URL from that header, so a server on :8765 hands back
    ``http://<ip>/renders/...`` and the download lands on port 80. When the
    URL names the configured server's host, keep its path (with the render
    signature) and use the configured base instead. A URL on another host
    (a relay or CDN) is left alone."""
    if not url.startswith("http"):
        return server.rstrip("/") + "/" + url.lstrip("/")
    _s, host, _p, path = _split_url(url)
    _ss, server_host, _sp, _spath = _split_url(server)
    if host.lower() == server_host.lower():
        return server.rstrip("/") + path
    return url


def mac_string(raw):
    return ":".join("%02X" % b for b in raw)


def default_device_id(prefix, raw_mac):
    # ^[a-z][a-z0-9_-]{1,31}$ : prefix starts with a letter, MAC tail is hex.
    return "%s_%02x%02x%02x" % (prefix, raw_mac[3], raw_mac[4], raw_mac[5])


class State:
    """Small JSON file holding the token, etag and wake-event counter.

    Kept separate from the user's server setting so a factory reset of the
    pairing (delete the file) never loses the server URL."""

    def __init__(self, path):
        self.path = path
        self.data = {}
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        if self.data.get(key) != value:
            self.data[key] = value
            self._dirty = True

    def save(self):
        if not getattr(self, "_dirty", False):
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f)
        try:
            import os
            try:
                os.remove(self.path)
            except OSError:
                pass
            os.rename(tmp, self.path)
        except OSError:
            pass
        self._dirty = False


class Client:
    def __init__(self, server, state, *, kind, device_id, mac, panel_w, panel_h,
                 gamut, rotation=0, name=None, timeout=30):
        self.server = server.rstrip("/")
        self.state = state
        self.kind = kind
        self.mac = mac
        self.panel_w = panel_w
        self.panel_h = panel_h
        self.gamut = gamut
        self.rotation = rotation
        self.name = name
        self.timeout = timeout
        # The server's id wins after a MAC claim, so prefer the stored one.
        self.device_id = state.get("device_id") or device_id
        self.last_error = None

    # -- helpers ---------------------------------------------------------

    def _headers(self, extra=None):
        h = {"X-Tesserae-Token": self.state.get("token") or ""}
        if extra:
            h.update(extra)
        return h

    def _url(self, path):
        return "%s/api/v1/device/%s%s" % (self.server, self.device_id, path)

    @property
    def paired(self):
        return bool(self.state.get("token"))

    def forget_pairing(self):
        for k in ("token", "etag", "device_id"):
            self.state.data.pop(k, None)
        self.state._dirty = True
        self.state.save()

    # -- pairing ---------------------------------------------------------

    def discover(self):
        """Announce; returns True once the server hands back a token."""
        body = {
            "device_id": self.device_id,
            "kind": self.kind,
            "panel_w": self.panel_w,
            "panel_h": self.panel_h,
            "rotation": self.rotation,
            "gamut": self.gamut,
            "fw_version": FW_VERSION,
            "mac": self.mac,
        }
        if self.name:
            body["name"] = self.name
        r = requests.post(self.server + "/api/v1/device/discover",
                          headers={"Content-Type": "application/json"},
                          data=json.dumps(body), timeout=self.timeout)
        try:
            if r.status_code != 200:
                self.last_error = "discover HTTP %d" % r.status_code
                return False
            resp = r.json()
        finally:
            r.close()
        token = resp.get("device_token")
        if not resp.get("registered") or not token:
            return False
        self.state.set("token", token)
        if resp.get("device_id"):
            self.device_id = resp["device_id"]
            self.state.set("device_id", self.device_id)
        self.state.set("etag", None)
        self.state.save()
        return True

    # -- frame -----------------------------------------------------------

    def next_event_id(self):
        n = (self.state.get("event_id") or 0) + 1
        self.state.set("event_id", n)
        return n

    def fetch_frame(self, buf, *, button=None, button_key=None, force=False):
        """Fill ``buf`` with the current frame. Returns NEW_FRAME, UNCHANGED,
        NO_FRAME, UNPAIRED or ERROR.

        ``buf`` is a preallocated bytearray of exactly the frame size, so the
        download never needs a second copy on a small heap."""
        query = []
        if button:
            query.append("button=" + _quote(button))
            if button_key:
                query.append("button_key=" + _quote(button_key))
            query.append("button_event_id=%d" % self.next_event_id())
            self.state.save()
        url = self._url("/frame")
        if query:
            url += "?" + "&".join(query)
        extra = {}
        etag = self.state.get("etag")
        if etag and not force:
            extra["If-None-Match"] = '"%s"' % etag
        r = requests.get(url, headers=self._headers(extra), timeout=self.timeout)
        try:
            code = r.status_code
            if code == 304:
                return UNCHANGED
            if code == 204:
                return NO_FRAME
            if code in (401, 403):
                # Token revoked or device deleted: pair again next wake.
                self.forget_pairing()
                return UNPAIRED
            if code != 200:
                self.last_error = "frame HTTP %d" % code
                return ERROR
            env = r.json()
        finally:
            r.close()
        gc.collect()
        raw_url = env.get("url")
        render_id = env.get("render_id")
        if not raw_url:
            self.last_error = "frame envelope has no url"
            return ERROR
        download_url = frame_url(self.server, raw_url)
        if env.get("format") not in (None, "bin"):
            self.last_error = "unexpected frame format %s" % env.get("format")
            return ERROR
        if not self._download(download_url, buf):
            return ERROR
        self.state.set("etag", render_id)
        self.state.save()
        return NEW_FRAME

    def _download(self, url, buf):
        r = requests.get(url, timeout=self.timeout)
        try:
            if r.status_code != 200:
                self.last_error = "download HTTP %d" % r.status_code
                return False
            mv = memoryview(buf)
            got = 0
            raw = r.raw
            while got < len(buf):
                n = raw.readinto(mv[got:])
                if not n:
                    break
                got += n
            if got != len(buf):
                self.last_error = "short frame: %d of %d bytes" % (got, len(buf))
                return False
            return True
        finally:
            r.close()

    # -- heartbeat -------------------------------------------------------

    def post_status(self, fields):
        """Send a heartbeat. Returns the parsed response dict ({} on failure)."""
        body = dict(fields)
        body.setdefault("fw_version", FW_VERSION)
        body.setdefault("mac", self.mac)
        r = requests.post(self._url("/status"),
                          headers=self._headers({"Content-Type": "application/json"}),
                          data=json.dumps(body), timeout=self.timeout)
        try:
            if r.status_code in (401, 403):
                self.forget_pairing()
                return {}
            if r.status_code != 200:
                return {}
            return r.json()
        finally:
            r.close()

    def log(self, message, level="info"):
        try:
            r = requests.post(self._url("/log"),
                              headers=self._headers({"Content-Type": "application/json"}),
                              data=json.dumps({"level": level, "msg": message}),
                              timeout=self.timeout)
            r.close()
        except Exception:
            pass
