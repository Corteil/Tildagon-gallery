"""Every menu page, drawn with Pillow in the three colour sets: fails if text leaves the round screen or
runs into other text. Pictures of them: python3 tests/render_menus.py FOLDER. The badge's own letters
are nearly these (Arimo; Liberation Sans is as wide)."""
import os, sys, runpy
os.environ["MODE"], os.environ["KB"] = "2026", "1"
HERE = os.path.dirname(os.path.abspath(__file__))
import io, math, types, contextlib
from PIL import Image, ImageDraw, ImageFont, ImageChops
OUT = sys.argv[1] if len(sys.argv) > 1 else None
K = 3
FONTS = [f for f in ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") if os.path.exists(f)]
if not FONTS:
    print("no font: menus not drawn"); print("ALL MENUS FIT"); sys.exit()

# the stand-ins and helpers are those of test_gallery.py, up to its first test
src = open(HERE + "/test_gallery.py").read()
g = {"__file__": HERE + "/test_gallery.py", "__name__": "stand_ins"}
exec(compile(src[:src.index("a = make([")], "stand_ins", "exec"), g)
import gallery.app as gapp, gallery.look as look, gallery.storage as storage, gallery.keep as keep


class Ctx:
    CENTER, MIDDLE, LEFT = "m", "mid", "l"

    def __init__(self):
        self.im = Image.new("RGB", (240 * K, 240 * K)); self.d = ImageDraw.Draw(self.im)
        self.font_size, self.text_align, self.line_width = 10, "m", 1
        self.path, self.at, self.c, self.boxes, self.clips, self.clipped = [], (0, 0), (255,) * 3, [], [], None

    def _p(self, x, y): return ((x + 120) * K, (y + 120) * K)
    def _f(self): return ImageFont.truetype(FONTS[0], round(self.font_size * K))
    def text_width(self, s): return self._f().getlength(s) / K
    def rgb(self, *c): self.c = tuple(round(255 * v) for v in c); return self
    def begin_path(self): self.path = []; return self
    def close_path(self): return self
    def move_to(self, x, y): self.at = (x, y); self.path = [(x, y)]; return self
    def line_to(self, x, y): self.path.append((x, y)); return self
    def rectangle(self, x, y, w, h): self.path = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]; return self
    def arc(self, x, y, r, a, b, _):
        self.path += [(x + r * math.cos(a + (b - a) * i / 40), y + r * math.sin(a + (b - a) * i / 40)) for i in range(41)]
        return self
    def fill(self):
        if len(self.path) > 2: self.d.polygon([self._p(*p) for p in self.path], fill=self.c)
        if self.path and max(x for x, _ in self.path) >= 120 and min(x for x, _ in self.path) <= -120:   # a band: it covers
            y0, y1 = min(y for _, y in self.path), max(y for _, y in self.path)
            self.boxes = [b for b in self.boxes if b[3] <= y0 or b[1] >= y1]
        if len(self.path) in (3, 41) and max(y for _, y in self.path) - min(y for _, y in self.path) < 12:     # arrows and dots
            xs, ys = [x for x, _ in self.path], [y for _, y in self.path]
            self.boxes.append([min(xs), min(ys), max(xs), max(ys), "a mark"])
        self.path = []; return self
    def stroke(self): self.d.line([self._p(*p) for p in self.path], fill=self.c, width=round(self.line_width * K)); return self
    def clip(self): self.clipped = [min(x for x, _ in self.path), min(y for _, y in self.path), max(x for x, _ in self.path), max(y for _, y in self.path)]; return self
    def save(self): self.clips.append(self.clipped); return self
    def restore(self): self.clipped = self.clips.pop(); return self
    def image(self, *a): return self
    def text(self, s):
        w, h = self.text_width(s), self.font_size * .72
        x = self.at[0] - (w / 2 if self.text_align == "m" else 0)
        box = [x, self.at[1] - h / 2, x + w, self.at[1] + h / 2]
        layer = Image.new("L", self.im.size); ImageDraw.Draw(layer).text(self._p(x, self.at[1]), s, 255, self._f(), "lm")
        if self.clipped:
            c = self.clipped; box = [max(box[0], c[0]), box[1], min(box[2], c[2]), box[3]]
            m = Image.new("L", self.im.size); ImageDraw.Draw(m).rectangle([*self._p(c[0], c[1]), *self._p(c[2], c[3])], 255)
            layer = ImageChops.multiply(layer, m)
        self.im.paste(self.c, mask=layer); self.boxes.append(box + [s]); return self


bad = []
def shoot(app, name):
    for n, kind in enumerate(look.NAMES):
        look._set = n
        c = Ctx(); app.draw(c)
        for i, b in enumerate(c.boxes):
            far = max(math.hypot(x, y) for x in (b[0], b[2]) for y in (b[1], b[3]))
            if far > 119: bad.append("%s, %s: off the screen: %s (%d)" % (name, kind, b[4], far))
            for o in c.boxes[:i]:
                if b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3]:
                    bad.append("%s, %s: %s over %s" % (name, kind, b[4], o[4]))
        shots.setdefault(kind, []).append((name, c.im))
    look._set = 0


shots = {}
names = ["Beach.jpg", "Castle.jpg", "A very long file name from a camera 0123.jpg"]
storage.title_real = storage.title
storage.title = lambda f: "Badge" if f == storage.KEPT else "HOLIDAY-PIX (6_1)"
a = g["make"](names)
a.state = "home"
for i, (n, _) in enumerate(gapp.HOME): a._tile = i; shoot(a, "Home " + n)
a.state = "settings"
for i, r in enumerate(a.ROWS):
    a._row = i; shoot(a, "Settings " + r)
a.hdmi_on = a._hdmi_failed = True; a._row = a.ROWS.index("HDMI screen"); shoot(a, "Settings HDMI not found")
a.hdmi_on = a._hdmi_failed = False
a.hdmi_want = True; shoot(a, "Settings HDMI not fitted"); a.hdmi_want = False
a._toast("No HDMI hexpansion found"); shoot(a, "Message"); a._toast_ms = 0
a._opts = [("HOLIDAY-PIX (6_1)", a.folder, "31 pictures"), ("Card 6_2", "/sdcard_6_2/Pictures", "1 picture"), ("SD card", "/sdcard/Pictures", "0 pictures"), ("Badge (kept)", storage.KEPT, "3 of 10 kept")]
a.state = "storage"
for i in range(4): a._opt = i; shoot(a, "Source %d" % i)
a._opts = a._opts[3:]; a._opt = 0; shoot(a, "Source, no card")
real, keep.count = keep.count, lambda: 3
a.state = "clear"; shoot(a, "Delete kept"); a._sure = 1; shoot(a, "Delete kept, picked")
keep.count = real
a.state = "search"; a._q = "beach"; a._pick = 22; shoot(a, "Search")
a.inputs.keyboard = True; shoot(a, "Search, keyboard"); a.state = "settings"; a._row = 2; shoot(a, "Settings, keyboard"); a.inputs.keyboard = False
a.state = "view"
a.sel = 0
class On: active, screen, full = True, None, None
real_hdmi, a.hdmi = a.hdmi, On()
for i in range(3):
    a.sel = i; a._shown = a._hdmi_path = p = a.entries[i]; a._caption = (names[i], "4000 x 3000"); a._kept = i == 1
    shoot(a, "HDMI view %d" % i)
a.state = "show"; a._since = 2000; shoot(a, "HDMI slideshow"); a._paused = True; shoot(a, "HDMI slideshow paused")
a.hdmi = real_hdmi; a._hdmi_path = None; a.state = "view"; a._rect = None
for note in (("Not enough memory", "for pictures.", "Restart the badge"), ("Can't read", names[2]), ("Too big", "4000 x 3000", "limit 57600 px")):
    a._note = note; shoot(a, note[0])
a = g["make"]([]); shoot(a, "No pictures")
a.query = "zebra crossing"; shoot(a, "No match")
a.query = ""; a.folder = storage.KEPT; shoot(a, "Nothing kept")
if OUT:
    os.makedirs(OUT, exist_ok=True)
    f = ImageFont.truetype(FONTS[0], 22)
    for kind, s in shots.items():
        S, cols = 360, 6
        sheet = Image.new("RGB", (cols * (S + 16), -(-len(s) // cols) * (S + 46)), (70, 70, 78)); d = ImageDraw.Draw(sheet)
        for i, (n, im) in enumerate(s):
            x, y = i % cols * (S + 16) + 8, i // cols * (S + 46) + 6
            m = Image.new("L", (720, 720)); ImageDraw.Draw(m).ellipse([0, 0, 719, 719], 255)
            sheet.paste(im.resize((S, S), Image.LANCZOS), (x, y), m.resize((S, S), Image.LANCZOS)); d.text((x + S / 2, y + S + 18), n, "white", f, "mm")
        sheet.save("%s/%s.png" % (OUT, kind.lower().replace(" ", "-")))
print("\n".join(bad))
assert not bad, "%d things don't fit" % len(bad)
print("ALL MENUS FIT")
