# Quiet Wi-Fi bring-up for both badges. The stock helpers draw "Connecting..."
# over the screen (Badger OS) or stop at a press-a-button error screen
# (Badgeware), which would wipe the dashboard on every wake or keep a battery
# badge awake indefinitely.

import time
import network

_wlan = None


def wlan():
    global _wlan
    if _wlan is None:
        _wlan = network.WLAN(network.STA_IF)
    return _wlan


def connect(ssid, psk, country=None, timeout_s=30):
    if not ssid:
        return False
    if country:
        try:
            import rp2
            rp2.country(country)
        except Exception:
            pass
    w = wlan()
    w.active(True)
    if w.isconnected():
        return True
    try:
        w.config(pm=0xA11140)  # CYW43 power-save off while we talk
    except Exception:
        pass
    w.connect(ssid, psk)
    deadline = time.ticks_add(time.ticks_ms(), timeout_s * 1000)
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        if w.isconnected():
            return True
        if w.status() < 0:  # wrong password, AP not found, connect failed
            break
        time.sleep_ms(200)
    w.active(False)
    return False


def mac_bytes():
    return bytes(wlan().config("mac"))


def ip():
    try:
        return wlan().ifconfig()[0]
    except Exception:
        return None


def rssi():
    try:
        return wlan().status("rssi")
    except Exception:
        return None
