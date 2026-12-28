"""A second screen on the HDMI hexpansion.

Normally the hexpansion mirrors the badge's own screen. With a firmware that has
`display.Screen` (hazanjon's feature/hdmi-mirror, see his display_manager app),
an app can instead draw on a second, independent 240 x 240 screen with its own
ctx, and that goes to the TV while the badge's screen shows something else.

    s = SecondScreen()
    s.start()           # takes the port from the mirror, False if there is none
    ctx = s.ctx()       # draw on it like any ctx (origin in the middle)
    s.show(ctx)         # send the frame
    s.stop()            # give the port back to the mirror

With picture mode in the hexpansion's firmware, s.photo("x.tdp") instead shows a full-colour
640 x 480 picture (photo.py), which the hexpansion does hold.

For the second screen the hexpansion does NOT hold a still: its firmware (testcard/src/main.c,
IDLE_AFTER_MS) shows "no signal" static when no row has arrived for 500 ms. So
keepalive(delta) must be called every frame; it resends the same frame (just a
retransmit of the screen's buffer, no drawing; get_ctx() and end_frame() are
always called as a pair, as the firmware expects) every KEEPALIVE_MS.
"""
try:
    import display
except ImportError:  # not on a badge
    display = None
try:
    import settings
except ImportError:
    settings = None

SIZE = 240
DRIVER = {"header": b"TDHD", "baudrate": 10_000_000}  # what the mirror uses too
KEEPALIVE_MS = 350   # resend the frame at least this often; the hexpansion shows static after 500 ms of silence
REFRESH_AFTER_MS = 100   # refresh() does nothing if a frame went less than this long ago


HDMI_VID, HDMI_PID = 0x1969, 0x4544   # what the HDMI hexpansion's EEPROM says it is


def find_slot():
    """The port the HDMI hexpansion is plugged into, from the badge's own list of hexpansions, or None."""
    try:
        from system.hexpansion.util import get_slots_by_vid_pid
        slots = get_slots_by_vid_pid(HDMI_VID, HDMI_PID)
        return slots[0] if slots else None
    except Exception:
        return None


def fitted():
    """Is an HDMI hexpansion plugged in now? The badge keeps its list up to date as they come and go.
    None if this badge firmware can't say."""
    try:
        from system.hexpansion.util import get_slots_by_vid_pid
        return bool(get_slots_by_vid_pid(HDMI_VID, HDMI_PID))
    except Exception:
        return None


def find_port():
    """The port of the HDMI hexpansion: the one that is mirroring right now, else
    the one the badge found by its EEPROM id, or None."""
    if display is None or fitted() is False:     # (a mirror stays on when its hexpansion is unplugged)
        return None
    for port in range(1, 7):
        try:
            if display.is_mirror_active(port):
                return port
        except Exception:
            pass
    return find_slot()


def mirroring(port):
    try:
        return bool(display.is_mirror_active(port))
    except Exception:
        return False


MASK_KEY = "hdmi_round_mask"     # HDMI Manager's setting: the two apps always agree
_mask = None                     # when there are no badge settings to keep it in


def round_mask():
    """Does the monitor hide the corners of a 240 x 240 picture, to look like the badge's round screen?"""
    on = settings.get(MASK_KEY) if settings else _mask
    return on is None or bool(on)


def set_round_mask(on):
    global _mask
    _mask = on
    if settings:
        settings.set(MASK_KEY, on)
        settings.save()
    send_mask()


def send_mask():
    """Tell the hexpansion, which goes back to round whenever it restarts. Older firmware ignores it."""
    port = find_slot()
    if port is None:
        return
    try:
        from machine import I2C
        I2C(port).writeto_mem(0x50, 0x21, b"\x01" if round_mask() else b"\x00", addrsize=16)
    except Exception as e:
        print("gallery: round mask:", repr(e))


class SecondScreen:
    def __init__(self):
        self.port = None
        self.screen = None
        self.error = None
        self._ctx = None       # the last frame sent
        self._quiet = 0        # ms since a frame was last sent
        self.full = None       # the open photo.Photo, while the monitor shows full-colour pictures
        self._can = None       # whether the hexpansion can do that (None: not asked yet)

    @property
    def active(self):
        return self.screen is not None or self.full is not None

    def can_photo(self):
        """True if the HDMI hexpansion there now can show full-colour pictures. Asked once, until stop()."""
        if self._can is None:
            self._can = False
            port = find_slot()
            if port is not None:
                try:
                    from .photo import Photo
                    Photo(port)
                    self._can = True
                except Exception as e:      # older firmware, or no answer
                    print("gallery: no full-colour pictures:", repr(e))
        return self._can

    def photo(self, path):
        """Show a full-colour picture (.tdp). False if that didn't work; then the second screen
        is still there to try."""
        if not self.can_photo():
            return False
        try:
            if self.full is None:
                from .photo import Photo
                full = Photo(find_slot())
                self._close_screen()
                self._detach(full.port)
                self.port, self.full = full.port, full
                full.open()
            self.full.show(path)
            return True
        except Exception as e:
            print("gallery: full-colour picture failed:", path, repr(e))
            self._can = False               # not again until the monitor has been given back
            if self.full is not None:
                self._close_full()
                self._attach(self.port)
            return False

    def _close_full(self):
        full, self.full = self.full, None
        try:
            full.close()
        except Exception as e:
            print("gallery: picture mode close failed:", repr(e))

    def _close_screen(self):
        if self.screen is None:
            return
        try:
            self.screen.deinit()
        except Exception as e:
            print("gallery: second screen deinit failed:", repr(e))
        self.screen = None
        self._ctx = None

    @staticmethod
    def _detach(port):
        try:
            if mirroring(port):
                display.detach_mirror(port)
        except Exception as e:
            print("gallery: mirror detach failed:", repr(e))

    def switch_on(self):
        """Start the badge mirroring to the HDMI hexpansion if it is not already,
        like the HDMI Manager app does. True if the hexpansion is there and mirroring, or can
        show full-colour pictures, which needs nothing special in the badge."""
        self._can = None
        if display is None or not hasattr(display, "attach_mirror"):
            self.error = "Needs the HDMI firmware"
            return self.can_photo()
        port = find_port()
        if port is None:
            self.error = "No HDMI hexpansion found"
            return False
        if self.screen is None and not mirroring(port):
            try:
                display.attach_mirror(port=port, baudrate=DRIVER["baudrate"], driver=DRIVER)
            except Exception as e:
                self.error = "HDMI: " + type(e).__name__
                print("gallery: mirror attach failed:", repr(e))
                return False
        send_mask()
        return True

    def start(self):
        """True once the second screen is up. Otherwise self.error says why."""
        if self.screen is not None:
            return True
        if display is None or not hasattr(display, "Screen"):
            self.error = "Needs the HDMI firmware"
            return False
        port = find_port()
        if port is None:
            self.error = "No HDMI hexpansion found"
            return False
        if self.full is not None:
            self._close_full()
        try:
            if mirroring(port):
                display.detach_mirror(port)
            self.screen = display.Screen(port=port, width=SIZE, height=SIZE,
                                         baudrate=DRIVER["baudrate"], driver=DRIVER)
            self.port = port
            send_mask()
        except Exception as e:
            self.screen = None
            self.error = "HDMI: " + type(e).__name__
            print("gallery: second screen failed:", repr(e))
            self._attach(port)
            return False
        return True

    def ctx(self):
        return self.screen.get_ctx()

    def show(self, ctx):
        self.screen.end_frame(ctx)
        self._ctx = ctx
        self._quiet = 0

    def refresh(self):
        """Send the last frame now: call it just before something slow, so the
        silence the hexpansion sees starts from this moment. (Not if one went a moment ago.)"""
        if self.screen is None or self._ctx is None or self._quiet < REFRESH_AFTER_MS:
            return False
        return self._send()

    def keepalive(self, delta):
        """Call every frame with the ms since the last call. Sends the last frame
        again unless the next frame (guessed to take as long as this one) would still
        arrive within KEEPALIVE_MS, so the hexpansion never shows static even when
        frames are slow. True if it sent."""
        if self.screen is None or self._ctx is None:
            return False
        self._quiet += delta
        if self._quiet + delta < KEEPALIVE_MS:
            return False
        return self._send()

    def _send(self):
        try:
            # get_ctx() saves the drawing state and end_frame() restores it, so they go
            # in pairs; the pixels already in the screen's buffer are sent as they are
            self.screen.end_frame(self.screen.get_ctx())
        except Exception as e:
            print("gallery: HDMI keepalive failed:", repr(e))
            return False
        self._quiet = 0
        return True

    def stop(self):
        """Give the port back to the mirror. Safe to call when not started."""
        self._can = None
        if not self.active:
            return
        if self.full is not None:
            self._close_full()
        self._close_screen()
        self._attach(self.port)

    def unplugged(self):
        """The hexpansion has gone: let go of its port, which another one may be put in."""
        self._can = None
        if self.full is not None:
            self._close_full()
        self._close_screen()
        for port in range(1, 7):
            self._detach(port)

    @staticmethod
    def _attach(port):
        if not hasattr(display, "attach_mirror"):
            return                  # a badge firmware without the mirror
        try:
            display.attach_mirror(port=port, baudrate=DRIVER["baudrate"], driver=DRIVER)
        except Exception as e:
            print("gallery: mirror re-attach failed:", repr(e))
