"""Host-side tests for src/tesserae_core.py.

Run with CPython: `python -m pytest tests`. A fake `urequests` module stands
in for MicroPython's, recording each request and replaying canned responses.
"""

import io
import json
import sys
import types
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"


class FakeResponse:
    def __init__(self, status_code, body=b"", headers=None):
        self.status_code = status_code
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.raw = io.BytesIO(self._body)
        self.headers = headers or {}
        self.closed = False

    def json(self):
        return json.loads(self._body)

    def close(self):
        self.closed = True


class FakeRequests(types.ModuleType):
    def __init__(self):
        super().__init__("urequests")
        self.calls = []
        self.queue = []

    def _next(self, method, url, headers=None, data=None, timeout=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "data": data})
        return self.queue.pop(0)

    def get(self, url, headers=None, timeout=None):
        return self._next("GET", url, headers=headers, timeout=timeout)

    def post(self, url, headers=None, data=None, timeout=None):
        return self._next("POST", url, headers=headers, data=data, timeout=timeout)


@pytest.fixture
def core(monkeypatch):
    fake = FakeRequests()
    monkeypatch.setitem(sys.modules, "urequests", fake)
    monkeypatch.syspath_prepend(str(SRC))
    sys.modules.pop("tesserae_core", None)
    import tesserae_core

    tesserae_core._fake = fake
    yield tesserae_core
    sys.modules.pop("tesserae_core", None)


def make_client(core, tmp_path, **state):
    path = tmp_path / "state.json"
    if state:
        path.write_text(json.dumps(state))
    st = core.State(str(path))
    return core.Client(
        "http://tesserae.local:8765/",
        st,
        kind="pimoroni_badger_2040_w",
        device_id="badger_aabbcc",
        mac="28:CD:C1:AA:BB:CC",
        panel_w=296,
        panel_h=128,
        gamut="mono",
    )


def test_default_device_id_matches_server_pattern(core):
    import re

    did = core.default_device_id("badger", bytes([0x28, 0xCD, 0xC1, 0xAA, 0xBB, 0x0C]))
    assert did == "badger_aabb0c"
    assert re.match(r"^[a-z][a-z0-9_-]{1,31}$", did)
    assert core.mac_string(bytes([0x28, 0xCD, 0xC1, 0xAA, 0xBB, 0x0C])) == "28:CD:C1:AA:BB:0C"


def test_discover_unregistered_then_claim_adopts_server_id(core, tmp_path):
    c = make_client(core, tmp_path)
    fake = core._fake
    fake.queue.append(FakeResponse(200, {"registered": False, "discovered": True, "retry_after_s": 30}))
    assert c.discover() is False
    sent = json.loads(fake.calls[0]["data"])
    assert fake.calls[0]["url"] == "http://tesserae.local:8765/api/v1/device/discover"
    assert sent["mac"] == "28:CD:C1:AA:BB:CC"
    assert sent["kind"] == "pimoroni_badger_2040_w"
    assert (sent["panel_w"], sent["panel_h"], sent["gamut"]) == (296, 128, "mono")

    fake.queue.append(FakeResponse(200, {"registered": True, "device_token": "tok", "device_id": "desk_badge"}))
    assert c.discover() is True
    assert c.device_id == "desk_badge"
    saved = json.loads((tmp_path / "state.json").read_text())
    assert saved["token"] == "tok" and saved["device_id"] == "desk_badge"


def test_frame_download_fills_buffer_and_stores_etag(core, tmp_path):
    c = make_client(core, tmp_path, token="tok")
    fake = core._fake
    frame = bytes(range(256)) * 18 + bytes(4736 - 256 * 18)
    fake.queue.append(FakeResponse(200, {"url": "http://tesserae.local:8765/renders/abc.bin",
                                         "format": "bin", "render_id": "abc"}))
    fake.queue.append(FakeResponse(200, frame))
    buf = bytearray(4736)
    assert c.fetch_frame(buf) == core.NEW_FRAME
    assert bytes(buf) == frame
    assert fake.calls[0]["headers"]["X-Tesserae-Token"] == "tok"
    assert "If-None-Match" not in fake.calls[0]["headers"]

    fake.queue.append(FakeResponse(304))
    assert c.fetch_frame(buf) == core.UNCHANGED
    assert fake.calls[2]["headers"]["If-None-Match"] == '"abc"'


def test_short_frame_is_an_error_and_keeps_old_etag(core, tmp_path):
    c = make_client(core, tmp_path, token="tok", etag="old")
    fake = core._fake
    fake.queue.append(FakeResponse(200, {"url": "u", "format": "bin", "render_id": "new"}))
    fake.queue.append(FakeResponse(200, b"\x00" * 100))
    assert c.fetch_frame(bytearray(4736), force=True) == core.ERROR
    assert "short frame" in c.last_error
    assert c.state.get("etag") == "old"


def test_button_wake_carries_name_key_and_increasing_event_id(core, tmp_path):
    c = make_client(core, tmp_path, token="tok", event_id=41)
    fake = core._fake
    fake.queue.append(FakeResponse(304))
    c.fetch_frame(bytearray(4736), button="right", button_key="c")
    url = fake.calls[0]["url"]
    assert url.endswith("/api/v1/device/badger_aabbcc/frame?button=right&button_key=c&button_event_id=42")
    fake.queue.append(FakeResponse(304))
    c.fetch_frame(bytearray(4736), button="left", button_key="a")
    assert fake.calls[1]["url"].endswith("button_event_id=43")


def test_revoked_token_forgets_pairing(core, tmp_path):
    c = make_client(core, tmp_path, token="tok", etag="e", device_id="desk_badge")
    core._fake.queue.append(FakeResponse(401))
    assert c.fetch_frame(bytearray(4736)) == core.UNPAIRED
    assert not c.paired
    assert c.state.get("device_id") is None


def test_no_frame_yet(core, tmp_path):
    c = make_client(core, tmp_path, token="tok")
    core._fake.queue.append(FakeResponse(204, {"status": 204}))
    assert c.fetch_frame(bytearray(4736)) == core.NO_FRAME


def test_status_returns_next_poll(core, tmp_path):
    c = make_client(core, tmp_path, token="tok")
    core._fake.queue.append(FakeResponse(200, {"next_poll_s": 900, "config": {"sleep_interval_s": 900}}))
    resp = c.post_status({"battery_mv": 3900, "rssi": -60})
    assert resp["next_poll_s"] == 900
    body = json.loads(core._fake.calls[0]["data"])
    assert body["battery_mv"] == 3900 and body["fw_version"] == core.FW_VERSION


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        # MicroPython's Host header drops the port, so the server's URL does too.
        ("http://192.168.1.20/renders/abc.bin?sig=x.y", "http://192.168.1.20:8765/renders/abc.bin?sig=x.y"),
        ("http://192.168.1.20:8765/renders/abc.bin", "http://192.168.1.20:8765/renders/abc.bin"),
        ("/renders/abc.bin", "http://192.168.1.20:8765/renders/abc.bin"),
        ("https://relay.example/renders/abc.bin", "https://relay.example/renders/abc.bin"),
    ],
)
def test_frame_url_is_pinned_to_the_configured_server(core, url, expected):
    assert core.frame_url("http://192.168.1.20:8765/", url) == expected


def test_download_uses_the_configured_port(core, tmp_path):
    c = make_client(core, tmp_path, token="tok")
    fake = core._fake
    fake.queue.append(FakeResponse(200, {"url": "http://tesserae.local/renders/abc.bin?sig=s",
                                         "format": "bin", "render_id": "abc"}))
    fake.queue.append(FakeResponse(200, bytes(4736)))
    assert c.fetch_frame(bytearray(4736)) == core.NEW_FRAME
    assert fake.calls[1]["url"] == "http://tesserae.local:8765/renders/abc.bin?sig=s"
