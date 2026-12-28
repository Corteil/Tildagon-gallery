"""Full-colour pictures on the HDMI hexpansion's monitor: 640 x 480, for firmware with picture mode.

The picture is a .tdp file, made on a computer by tools/prepare.py --hdmi. The hexpansion holds it
until the next one, so nothing has to be sent again. This is showpic.py from the hexpansion's own
repo (firmware/picture), cut down: the protocol is described there.

    p = Photo(port)         # OSError if the hexpansion's firmware can't do it
    p.open()                # the monitor changes from the mirror to pictures
    p.show("x.tdp")         # about 0.3 s
    p.close()               # the monitor is free again; the caller restarts the mirror
"""
import time

ROWS, ROW_BYTES = 120, 1280
ADDR, STATUS, MODE = 0x50, 0x8040, 0x22
BAUD = 10_000_000


class Photo:
    def __init__(self, port):
        from machine import I2C
        self.port = port
        self.spi = None
        self._i2c = I2C(port)
        self._number = 0
        if self._status()[:4] != b"PIC1":
            raise OSError("no picture mode")

    def _status(self):
        return self._i2c.readfrom_mem(ADDR, STATUS, 32, addrsize=16)

    def _mode(self, n):
        self._i2c.writeto_mem(ADDR, MODE, bytes((n,)), addrsize=16)

    def open(self):
        from machine import SPI, Pin
        from system.hexpansion.config import HexpansionConfig
        pins = HexpansionConfig(self.port).pin      # HS_F data, HS_G clock, HS_H chip select
        self._cs = pins[2]
        self._cs.init(Pin.OUT, value=1)
        self.spi = SPI(1, baudrate=BAUD, polarity=0, phase=0, sck=pins[1], mosi=pins[0], miso=pins[3])
        self._mode(3)
        for _ in range(50):
            time.sleep_ms(10)
            if self._status()[5]:
                return
        raise OSError("picture mode did not start")

    def show(self, path):
        self._number = self._number % 255 + 1
        packet = bytearray(8 + ROW_BYTES)
        packet[:4] = b"TDHP"
        packet[5] = self._number
        total, data = bytearray(2), memoryview(packet)[8:]
        with open(path, "rb") as f:
            if f.read(4) != b"TDP1":
                raise OSError("not a picture for the monitor")
            rows = range(ROWS)
            for _ in range(5):
                for row in rows:
                    f.seek(4 + row * (2 + ROW_BYTES))
                    f.readinto(total)
                    if f.readinto(data) != ROW_BYTES:
                        raise OSError("the picture file is too short")
                    check = (total[0] | total[1] << 8) + (row << 8) + self._number
                    packet[4], packet[6], packet[7] = row, check & 255, check >> 8 & 255
                    self._cs.value(0)
                    self.spi.write(packet)
                    self._cs.value(1)
                time.sleep_ms(5)        # the last row is still being unpacked
                s = self._status()
                rows = range(ROWS) if s[4] != self._number else [r for r in range(ROWS) if not s[6 + r // 8] >> (r & 7) & 1]
                if not rows:
                    return
        raise OSError("%d rows did not arrive" % len(rows))

    def close(self):
        try:
            self._mode(0)
        except OSError:                 # unplugged
            pass
        if self.spi is not None:
            time.sleep_ms(150)          # two pictures: the hexpansion goes back to its mirror first
            self.spi.deinit()
            self.spi = None
