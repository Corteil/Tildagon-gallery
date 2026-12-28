from math import pi, sin, cos, atan2

from system.eventbus import eventbus
from events.input import Buttons, BUTTON_TYPES, ButtonDownEvent, ButtonUpEvent

# 2026 front board extras. Missing on the 2024 badge, so optional.
try:
    from events.joystick import JOYSTICK_BUTTON_TYPES
except ImportError:
    JOYSTICK_BUTTON_TYPES = {}
try:
    from frontboards.twentysix import TOUCH
except ImportError:
    TOUCH = {}
try:
    from events.keyboard import KEYBOARD_BUTTONS
except ImportError:
    KEYBOARD_BUTTONS = {}

PADS = 12  # touch pads in the 2026 ring, TOUCH01..TOUCH12, clockwise
KEYS = ("UP", "DOWN", "LEFT", "RIGHT", "CONFIRM", "CANCEL")
ARROWS = ("UP", "DOWN", "LEFT", "RIGHT")  # these repeat while held
HOLD_MS = 500    # held this long before repeating starts
REPEAT_MS = 200  # then one repeat per this many ms: the same as in the other apps
QUEUE_MAX = 8        # presses kept between two frames
MAX_FRAME_MS = 100   # a frame counts for at most this long towards a hold, so a slow frame can't fake one
# USB keyboard keys beyond arrows/Enter/Escape (those arrive as the six keys)
KEYBOARD_EXTRA = (("SPACE", "NEXT"), ("BACKSPACE", "PREV"))
ON_KEYBOARD = {"C": "Enter", "F": "Esc", "B": "Right", "E": "Left"}
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def _has(kind, button):
    try:
        return kind in button
    except TypeError:
        return kind == button


def _add(names, name):
    if name not in names:
        names.append(name)


class Inputs:
    """Input for both the 2024 and 2026 badges.

    owner             the App. Button events only reach the focused app, so
                      handlers are registered against it, not a stand-in.
    keys(delta)       names pressed since the last call (delta = ms since the
                      last call, drives hold-to-repeat). Any of:
                        KEYS                  UP DOWN LEFT RIGHT CONFIRM CANCEL
                        "NEXT" / "PREV"       USB keyboard Space / Backspace
                        "a".."z"              a letter typed on a USB keyboard
                      The 2026 joystick maps onto KEYS (SELECT is CONFIRM) and
                      a press seen twice only counts once.
    hint(C="save")    what the buttons do: "C: save  F: back", or "Enter: save  Esc: back"
                      if the last press was on a keyboard
    touch_position()  finger position on the 2026 touch ring as 0..12 (pad
                      numbers, clockwise), or None when untouched or when
                      the badge has no touch pads.
    """

    def __init__(self, owner):
        self._owner = owner
        self._buttons = Buttons(owner)
        self._touched = set()
        self._queue = []
        self._held = {}
        self._bound = False
        self.keyboard = False      # was the last press on a keyboard?
        self.bind()

    def hint(self, **does):
        """hint(C="save", F="back"): C first, F last."""
        order = sorted(does, key=lambda k: (k == "F", k != "C", k))
        return "  ".join("%s: %s" % (ON_KEYBOARD[k] if self.keyboard else k, does[k]) for k in order)

    def bind(self):
        """True if it wasn't already: the app has just come to the front."""
        # The six standard keys are read from Buttons each frame, and also queued from
        # their ButtonDownEvents: a frame can be slower than a tap (HDMI sends block for
        # 100 ms), and a tap that starts and ends between two polls would be missed.
        # The 2026 joystick and touch ring need the events too.
        if not self._bound:
            eventbus.on(ButtonDownEvent, self._down, self._owner)
            eventbus.on(ButtonUpEvent, self._up, self._owner)
            self._bound = True
            return True
        return False

    def unbind(self):
        if self._bound:
            eventbus.remove(ButtonDownEvent, self._down, self._owner)
            eventbus.remove(ButtonUpEvent, self._up, self._owner)
            self._bound = False
        self._touched.clear()

    def _down(self, event):
        find = getattr(event.button, "find_parent_in_group", None)
        if find:
            self.keyboard = find("Keyboard") is not None
        for name in KEYS:
            if _has(BUTTON_TYPES[name], event.button) and len(self._queue) < QUEUE_MAX:
                self._queue.append(name)
        for name in JOYSTICK_BUTTON_TYPES:
            if _has(JOYSTICK_BUTTON_TYPES[name], event.button):
                self._queue.append("CONFIRM" if name == "SELECT" else name)
        for name in TOUCH:
            if _has(TOUCH[name], event.button):
                self._touched.add(int(name[5:]) - 1)

    def _up(self, event):
        for name in TOUCH:
            if _has(TOUCH[name], event.button):
                self._touched.discard(int(name[5:]) - 1)

    def flush(self):
        """Forget presses and holds seen while the app was busy.

        Buttons.clear() is not used: it also wipes the latch that stops a key
        that is still down from counting as a new press, so a held (or bouncing)
        CONFIRM started the next slow job as soon as the last one ended, forever,
        and CANCEL presses were lost. Reading each key once uses up a press
        and keeps the latch."""
        self._queue = []
        self._held = {}
        b = self._buttons
        for name in KEYS:
            b.pressed(BUTTON_TYPES[name])
        for t in KEYBOARD_BUTTONS.values():
            b.pressed(t)

    def keys(self, delta=0):
        delta = min(delta, MAX_FRAME_MS)
        names = []  # in the order pressed, each once, so frames behave the same every run
        for n in self._queue:
            if n not in names:
                names.append(n)
        self._queue = []
        b = self._buttons
        for name in KEYS:
            t = BUTTON_TYPES[name]
            if b.pressed(t):
                _add(names, name)
                self._held[name] = 0
            elif name in ARROWS:
                if b.get(t):
                    h = self._held.get(name, 0) + delta
                    if h >= HOLD_MS:
                        h -= REPEAT_MS
                        _add(names, name)
                    self._held[name] = h
                else:
                    self._held[name] = 0
        if KEYBOARD_BUTTONS:
            for key, name in KEYBOARD_EXTRA:
                t = KEYBOARD_BUTTONS.get(key)
                if t is not None and b.pressed(t):
                    _add(names, name)
            for ch in LETTERS:
                t = KEYBOARD_BUTTONS.get(ch.upper())
                if t is not None and b.pressed(t):
                    _add(names, ch)
        return names

    def touch_position(self):
        if not self._touched:
            return None
        sx = sy = 0.0
        for i in self._touched:
            a = i * 2 * pi / PADS
            sx += cos(a)
            sy += sin(a)
        if sx * sx + sy * sy < 1e-6:  # opposite pads cancel out
            return None
        return (atan2(sy, sx) % (2 * pi)) * PADS / (2 * pi)
