# Settings for the badge app, with defaults.
# This module is tesserae_settings, not tesserae_config, on purpose: the
# settings file on the badge is /tesserae_config.py, and MicroPython looks
# in / before /lib, so a module of the same name was never the one imported
# ("'module' object has no attribute 'load'").
#
# Override any of them in a `tesserae_config.py` beside the badge's own
# settings file (secrets.py on Badger 2350, WIFI_CONFIG.py on Badger 2040 W).
# That file only needs the settings you change, and reinstalling the app
# never touches it. See config/tesserae_config.py in the repo for a
# commented copy of every setting.
#
# How often the badge refreshes is not here: Tesserae sets it per device
# (Settings -> Devices -> the badge -> Sleep interval), so it can follow
# schedules and quiet hours.

DEFAULTS = {
    # Tesserae server, e.g. "http://192.168.1.20:8765". Falls back to
    # TESSERAE_URL in secrets.py / WIFI_CONFIG.py.
    "SERVER_URL": None,
    # Name suggested on the Register card in Tesserae.
    "NAME": None,
    # Seconds the badge stays awake after a refresh on battery, so HOME and
    # quick button presses work before it powers off.
    "LINGER_S": 5,
    # On USB power, stay awake between refreshes instead of powering off.
    "STAY_AWAKE_ON_USB": True,
    # Activity light while the badge works: "pulse", "steady" or "off".
    # Badger 2350: the four case lights. Badger 2040 W: the front LED.
    "LIGHTS": "pulse",
    # Light brightness, 0.0 to 1.0.
    "LIGHT_LEVEL": 0.6,
    # What each button sends to Tesserae. The value is the action name the
    # device's button map falls back to (left = previous, right = next,
    # refresh = repaint now); the button's own key (a, b, c, up, down) is
    # always sent too, so a button map can bind each one directly. None
    # turns a button off.
    "BUTTONS": {
        "a": "left",
        "b": "refresh",
        "c": "right",
        "up": "left",
        "down": "right",
    },
    # How the panel refreshes a new frame: "full" (slowest, all four greys
    # on Badger 2350, least ghosting), "medium" or "fast" (quicker; on Badger
    # 2350 these drop to black and white).
    "REFRESH": "full",
    # Give up on Wi-Fi after this many seconds and try again later.
    "WIFI_TIMEOUT_S": 30,
    # Seconds between pairing checks while waiting for Register.
    "PAIR_POLL_S": 30,
}

_LIGHT_MODES = ("pulse", "steady", "off")
_REFRESH_MODES = ("full", "medium", "fast")
_BUTTON_KEYS = ("a", "b", "c", "up", "down")


def _num(value, default, lo, hi, kind=int):
    try:
        v = kind(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def validate(raw):
    """Merge ``raw`` over DEFAULTS, clamping or dropping bad values. Returns
    (config, problems) where problems lists what was ignored."""
    cfg = {}
    for k, v in DEFAULTS.items():
        cfg[k] = dict(v) if isinstance(v, dict) else v
    problems = []
    for key, value in raw.items():
        if key not in DEFAULTS:
            if key.isupper():
                problems.append("unknown setting " + key)
            continue
        if key in ("SERVER_URL", "NAME"):
            if value is None or isinstance(value, str):
                cfg[key] = value or None
            else:
                problems.append(key + " must be text")
        elif key == "LINGER_S":
            cfg[key] = _num(value, DEFAULTS[key], 0, 600)
        elif key == "WIFI_TIMEOUT_S":
            cfg[key] = _num(value, DEFAULTS[key], 5, 120)
        elif key == "PAIR_POLL_S":
            cfg[key] = _num(value, DEFAULTS[key], 10, 600)
        elif key == "LIGHT_LEVEL":
            cfg[key] = _num(value, DEFAULTS[key], 0.0, 1.0, float)
        elif key == "STAY_AWAKE_ON_USB":
            cfg[key] = bool(value)
        elif key == "LIGHTS":
            if value in _LIGHT_MODES:
                cfg[key] = value
            elif value is False or value is None:
                cfg[key] = "off"
            else:
                problems.append("LIGHTS must be pulse, steady or off")
        elif key == "REFRESH":
            if value in _REFRESH_MODES:
                cfg[key] = value
            else:
                problems.append("REFRESH must be full, medium or fast")
        elif key == "BUTTONS":
            if not isinstance(value, dict):
                problems.append("BUTTONS must be a dict")
                continue
            for bkey, action in value.items():
                if bkey not in _BUTTON_KEYS:
                    problems.append("unknown button " + str(bkey))
                elif action is None or (isinstance(action, str) and action):
                    cfg["BUTTONS"][bkey] = action
                else:
                    problems.append("button %s needs an action name or None" % bkey)
    return cfg, problems


def load(path, fallback=None):
    """Read the user's config file (a Python file of NAME = value lines)
    over the defaults. A missing file is fine; a broken one is reported in
    problems and ignored, so a typo never stops the badge from starting.

    ``fallback`` is the badge's settings module (secrets / WIFI_CONFIG),
    read for TESSERAE_URL and TESSERAE_NAME."""
    raw = {}
    problems = []
    try:
        with open(path) as f:
            source = f.read()
    except OSError:
        source = None
    if source is not None:
        ns = {}
        try:
            exec(source, ns)
            raw = {k: v for k, v in ns.items() if not k.startswith("_")}
        except Exception as e:
            problems.append("%s: %s" % (path.rsplit("/", 1)[-1], e))
    cfg, more = validate(raw)
    problems.extend(more)
    if fallback is not None:
        if not cfg["SERVER_URL"]:
            cfg["SERVER_URL"] = getattr(fallback, "TESSERAE_URL", None) or None
        if not cfg["NAME"]:
            cfg["NAME"] = getattr(fallback, "TESSERAE_NAME", None) or None
    return cfg, problems
