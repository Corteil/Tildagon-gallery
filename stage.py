"""Slideshow staging in PSRAM: a small RAM disk holding the next few shrunk
pictures, so the slideshow doesn't wait on the SD card between slides. The
disk is an ordinary bytearray (a big allocation, so it lands in PSRAM).
ctx.image() only takes a file path, hence a RAM *disk* and not just buffers.

If the firmware can't mount it, or drawing from it fails, `enabled` goes False
and the slideshow reads straight from the card.
"""
import os

try:
    from time import ticks_ms, ticks_diff
except ImportError:       # not MicroPython (the PC tests)
    import time as _time

    def ticks_ms():
        return int(_time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b

MOUNT = "/gallery_ram"
BLOCKS = 320           # x 512 bytes = 160 KB: four shrunk pictures are 30 to 80 KB. With 512 KB here, a
                       # screenshot (115 KB in one piece) made Python take all the memory pictures are drawn with
ROOM = 600 * 1024      # leave a free block this big for the badge to unpack a picture in
enabled = True
_files = {}            # source path -> path in the RAM disk
_mounted = False
_cur = None            # a copy in progress: [src, dst, source file, destination file]


def room():
    """The largest free block outside Python's heap, or None if there is no telling. ctx.image()
    unpacks pictures there, and draws nothing, without an error, when it is too small."""
    try:
        import esp32
        return max(h[2] for h in esp32.idf_heap_info(esp32.HEAP_DATA))
    except (ImportError, AttributeError, ValueError):
        return None


class _RAM:
    def __init__(self, blocks):
        self.data = bytearray(blocks * 512)
        self.blocks = blocks

    def readblocks(self, n, buf, off=0):
        a = n * 512 + off
        buf[:] = self.data[a:a + len(buf)]

    def writeblocks(self, n, buf, off=0):
        a = n * 512 + off
        self.data[a:a + len(buf)] = buf

    def ioctl(self, op, arg):
        if op == 4:
            return self.blocks
        if op == 5:
            return 512
        return 0


def start():
    """Mount the RAM disk. False (and staging off) if that isn't possible."""
    global enabled, _mounted
    if _mounted:
        return True
    if not enabled:
        return False
    import gc
    gc.collect()
    dev = None
    try:
        import vfs
        dev = _RAM(BLOCKS)
        left = room()
        if left is not None and left < ROOM:
            print("gallery: no RAM disk: only", left, "bytes left for pictures")
            dev = None
            gc.collect()
            return False        # from the card this time; the next slideshow tries again
        vfs.VfsFat.mkfs(dev)
        vfs.mount(vfs.VfsFat(dev), MOUNT)
        _mounted = True
    except Exception as e:  # no vfs, no memory ...
        print("gallery: no RAM disk:", repr(e))
        enabled = False
    return _mounted


def stop():
    global _mounted
    cancel()
    _files.clear()
    if _mounted:
        try:
            import vfs
            vfs.umount(MOUNT)
        except Exception:
            pass
        _mounted = False
    import gc
    gc.collect()


def disable():
    global enabled
    enabled = False
    stop()


def lookup(src):
    """Path of the staged copy of src, or None."""
    return _files.get(src) if _mounted else None


def copying():
    """The source path being copied right now, or None."""
    return _cur[0] if _cur else None


def begin(src):
    """Start copying src into the RAM disk in slices (see step). False if there is
    nothing to do: it is already there, or can't be staged."""
    global _cur
    if not _mounted or src in _files or _cur:
        return False
    dst = "%s/%x.jpg" % (MOUNT, hash(src) & 0xFFFFFFF)
    try:
        _cur = [src, dst, open(src, "rb"), open(dst, "wb")]
    except OSError:
        _cur = None
        return False
    return True


def step(budget_ms=80):
    """Copy for up to budget_ms. True when this copy has finished (staged, or given up)."""
    global _cur
    if not _cur:
        return True
    src, dst, f, g = _cur
    buf = bytearray(2048)
    t0 = ticks_ms()
    try:
        while True:
            n = f.readinto(buf)
            if not n:
                break
            g.write(memoryview(buf)[:n])
            if ticks_diff(ticks_ms(), t0) >= budget_ms:
                return False          # more to do next frame
    except OSError:  # disk full or card trouble: leave it unstaged
        cancel()
        return True
    f.close()
    g.close()
    _files[src] = dst
    _cur = None
    return True


def cancel():
    """Give up the copy in progress."""
    global _cur
    if _cur:
        src, dst, f, g = _cur
        _cur = None
        for h in (f, g):
            try:
                h.close()
            except Exception:
                pass
        try:
            os.remove(dst)
        except OSError:
            pass


def put(src):
    """Copy src into the RAM disk. True if it is there afterwards."""
    if not _mounted:
        return False
    if src in _files:
        return True
    dst = "%s/%x.jpg" % (MOUNT, hash(src) & 0xFFFFFFF)
    buf = bytearray(2048)
    try:
        with open(src, "rb") as f, open(dst, "wb") as g:
            while True:
                n = f.readinto(buf)
                if not n:
                    break
                g.write(memoryview(buf)[:n])
    except OSError:  # disk full or card trouble: leave it unstaged
        try:
            os.remove(dst)
        except OSError:
            pass
        return False
    _files[src] = dst
    return True


def keep_only(sources):
    """Delete staged copies that aren't in sources."""
    for s in [s for s in _files if s not in sources]:
        try:
            os.remove(_files.pop(s))
        except OSError:
            _files.pop(s, None)
