# Activity light shared by both badges: pulses (or glows steady) while the
# badge is working, off when idle. The board passes a function that sets the
# light to a level from 0.0 to 1.0 (Badger 2350: the case lights; Badger
# 2040 W: the front LED).
#
# A soft timer does the pulsing, and both e-ink drivers service pending
# callbacks while they wait on the panel, so it keeps pulsing through a
# refresh.


class Activity:
    PERIOD_MS = 300

    def __init__(self, set_level, mode="pulse", level=0.6):
        self._set = set_level
        self.mode = mode
        self.level = level
        self._timer = None
        self._phase = 0

    def _apply(self, value):
        try:
            self._set(value)
        except Exception:
            pass

    def busy(self, on):
        if self._timer is not None:
            self._timer.deinit()
            self._timer = None
        if not on or self.mode == "off" or self.level <= 0:
            self._apply(0)
            return
        if self.mode == "steady":
            self._apply(self.level)
            return
        self._phase = 0
        low = self.level * 0.08

        def tick(_t):
            self._phase ^= 1
            self._apply(self.level if self._phase else low)

        try:
            import machine
            self._timer = machine.Timer(-1, period=self.PERIOD_MS,
                                        mode=machine.Timer.PERIODIC, callback=tick)
        except Exception:
            self._apply(self.level)  # no timer on this build: glow steady
