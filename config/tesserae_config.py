# Tesserae badge app settings.
#
# Copy this file to the badge:
#   Badger 2350:   the top of the BADGER disk (double-tap RESET), beside secrets.py
#   Badger 2040 W: the root of the filesystem (/tesserae_config.py), beside WIFI_CONFIG.py
#
# Every setting is optional: delete or comment out a line to keep its default.
# Reinstalling the app never overwrites this file. If a value is wrong the
# badge keeps its default for that setting and reports it in Tesserae under
# Settings -> Events.
#
# Wi-Fi stays in secrets.py (2350) or WIFI_CONFIG.py (2040 W). How often the
# badge refreshes is set in Tesserae: Settings -> Devices -> the badge ->
# Sleep interval.

# Your Tesserae server. Use its IP address: these boards can't look up
# .local names.
SERVER_URL = "http://192.168.1.20:8765"

# Name suggested on the Register card when you pair.
# NAME = "Desk badge"

# Seconds to stay awake after each refresh on battery, so HOME and quick
# button presses work before the badge powers off.
# LINGER_S = 5

# On USB power, stay awake between refreshes instead of powering off.
# STAY_AWAKE_ON_USB = True

# Activity light while the badge works: "pulse", "steady" or "off".
# Badger 2350 uses its four case lights, Badger 2040 W its front LED.
# LIGHTS = "pulse"
# LIGHT_LEVEL = 0.6          # 0.0 to 1.0

# What each button sends. left = previous dashboard, right = next,
# refresh = repaint now. The button's own key (a, b, c, up, down) is always
# sent as well, so Tesserae's button map can give each one its own
# dashboard. None turns a button off. List only the buttons you change.
# BUTTONS = {
#     "a": "left",
#     "b": "refresh",
#     "c": "right",
#     "up": "left",
#     "down": "right",
# }

# How the panel refreshes a new frame: "full" (slowest, all four greys on
# Badger 2350, least ghosting), "medium" or "fast" (quicker; on Badger 2350
# these drop to black and white).
# REFRESH = "full"

# Seconds to wait for Wi-Fi before giving up until the next wake.
# WIFI_TIMEOUT_S = 30

# Seconds between pairing checks while waiting for Register in Tesserae.
# PAIR_POLL_S = 30
