"""Wake-cycle tests for src/tesserae_app.py with a fake board and fake HTTP."""

import json
import sys

import pytest

from test_core import FakeRequests, FakeResponse, SRC


class FakeBoard:
    kind = "pimoroni_badger_2040_w"
    id_prefix = "badger"
    panel_w, panel_h, gamut = 296, 128, "mono"
    native_w, native_h, rotation = 128, 296, 90
    frame_bytes = 4736
    config_file = "WIFI_CONFIG.py"
    name = None

    def __init__(self, tmp_path, server="http://10.0.0.2:8765", wifi=True):
        self.state_path = str(tmp_path / "state.json")
        self.server_url = server
        self.wifi = wifi
        self.painted = []
        self.messages = []

    def connect_wifi(self, timeout_s):
        return self.wifi

    def mac_bytes(self):
        return bytes([0x28, 0xCD, 0xC1, 0x01, 0x02, 0x03])

    def ip(self):
        return "10.0.0.9"

    def rssi(self):
        return -55

    def status_fields(self):
        return {}

    def paint(self, buf):
        self.painted.append(bytes(buf))

    def message(self, title, lines):
        self.messages.append((title, lines))


@pytest.fixture
def mods(monkeypatch):
    fake = FakeRequests()
    monkeypatch.setitem(sys.modules, "urequests", fake)
    monkeypatch.syspath_prepend(str(SRC))
    for m in ("tesserae_core", "tesserae_app"):
        sys.modules.pop(m, None)
    import tesserae_app

    monkeypatch.setattr(tesserae_app.time, "sleep", lambda s: None)
    yield tesserae_app, fake
    for m in ("tesserae_core", "tesserae_app"):
        sys.modules.pop(m, None)


def _frame_responses(fake, render_id="r1", fill=0xAA):
    fake.queue.append(FakeResponse(200, {"url": "http://10.0.0.2:8765/renders/%s.bin" % render_id,
                                         "format": "bin", "render_id": render_id}))
    fake.queue.append(FakeResponse(200, bytes([fill]) * 4736))


def test_missing_server_url_shows_setup_notice(mods, tmp_path):
    app_mod, fake = mods
    board = FakeBoard(tmp_path, server=None)
    assert app_mod.App(board).cycle() == app_mod.MAX_SLEEP_S
    assert "SERVER_URL" in board.messages[0][1][1]
    assert fake.calls == []


def test_pairing_shows_notice_once_then_first_frame_paints(mods, tmp_path):
    app_mod, fake = mods
    board = FakeBoard(tmp_path)
    app = app_mod.App(board)
    for _ in range(3):
        fake.queue.append(FakeResponse(200, {"registered": False}))
    fake.queue.append(FakeResponse(200, {"registered": True, "device_token": "tok",
                                         "device_id": "badger_010203"}))
    assert app.cycle() == 1
    assert [m[0] for m in board.messages] == ["Pair this badge"]
    assert "badger_010203" in board.messages[0][1]
    announce = json.loads(fake.calls[0]["data"])
    assert (announce["panel_w"], announce["panel_h"], announce["rotation"]) == (128, 296, 90)

    fake.queue.append(FakeResponse(200, {"next_poll_s": 1800}))
    _frame_responses(fake)
    assert app.cycle() == 1800
    assert board.painted == [bytes([0xAA]) * 4736]
    status = [c for c in fake.calls if c["url"].endswith("/status")][0]
    assert json.loads(status["data"])["ip"] == "10.0.0.9"


def test_unchanged_frame_does_not_repaint_and_refresh_forces(mods, tmp_path):
    app_mod, fake = mods
    board = FakeBoard(tmp_path)
    (tmp_path / "state.json").write_text(json.dumps({"token": "tok", "etag": "r1"}))
    app = app_mod.App(board)

    fake.queue.append(FakeResponse(200, {"next_poll_s": 600}))
    fake.queue.append(FakeResponse(304))
    assert app.cycle() == 600
    assert board.painted == []
    assert fake.calls[1]["headers"]["If-None-Match"] == '"r1"'

    fake.queue.append(FakeResponse(200, {}))
    _frame_responses(fake, "r2")
    app.cycle(("refresh", "b"))
    frame_call = fake.calls[3]
    assert "button=refresh&button_key=b" in frame_call["url"]
    assert "If-None-Match" not in frame_call["headers"]
    assert len(board.painted) == 1


def test_wifi_failure_keeps_frame_on_glass(mods, tmp_path):
    app_mod, fake = mods
    board = FakeBoard(tmp_path, wifi=False)
    (tmp_path / "state.json").write_text(json.dumps({"token": "tok", "etag": "r1"}))
    assert app_mod.App(board).cycle() == 300
    assert board.messages == []


def test_notice_drops_etag_so_next_wake_fetches_full_frame(mods, tmp_path):
    app_mod, fake = mods
    board = FakeBoard(tmp_path)
    (tmp_path / "state.json").write_text(json.dumps({"token": "tok", "etag": "r1"}))
    app = app_mod.App(board)
    fake.queue.append(FakeResponse(200, {}))
    fake.queue.append(FakeResponse(204, {"status": 204}))
    app.cycle()
    assert "Bind a dashboard" in " ".join(board.messages[-1][1])
    assert app.state.get("etag") is None
