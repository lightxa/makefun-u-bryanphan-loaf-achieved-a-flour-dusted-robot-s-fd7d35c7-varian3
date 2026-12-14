#!/usr/bin/env python3
"""Loaf Achieved, variant 3: The Counterbalance.

A tiny flour-dusted kitchen robot balances on a crate, leaning hard one
way while its first lopsided sourdough leans the other, like a tower it
refuses to let fall. Pure stdlib, deterministic, no network.
Writes /output/entry.png (1024x1024), with a local fallback.
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2  # supersampling for clean edges


def hexcol(s):
    s = s.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self, w, h, ss):
        self.w, self.h, self.ss = w * ss, h * ss, ss
        self.px = bytearray(self.w * self.h * 3)

    def span(self, y, x0, x1, col):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0)); x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        row = y * self.w * 3
        self.px[row + x0 * 3: row + (x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)

    def poly(self, pts, col):
        """Scanline polygon fill. pts in final-image coordinates."""
        s = self.ss
        pts = [(x * s, y * s) for x, y in pts]
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    nodes.append(x1 + (yc - yy1) * (x2 - x1) / (yy2 - yy1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, math.ceil(nodes[i] - 0.5), math.floor(nodes[i + 1] - 0.5), col)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0, a0=0.0, a1=360.0):
        steps = max(24, int(abs(a1 - a0) / 4))
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts = [(cx, cy)] if abs(a1 - a0) < 359 else []
        for i in range(steps + 1):
            t = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.poly(pts, col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def rrect(self, cx, cy, w, h, r, col, rot=0.0):
        pts = []
        for ccx, ccy, start in ((w/2-r, -h/2+r, -90), (w/2-r, h/2-r, 0),
                                (-w/2+r, h/2-r, 90), (-w/2+r, -h/2+r, 180)):
            for i in range(9):
                t = math.radians(start + 90 * i / 8)
                pts.append((ccx + r * math.cos(t), ccy + r * math.sin(t)))
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        self.poly([(cx + x * cr - y * sr, cy + x * sr + y * cr) for x, y in pts], col)

    def capsule(self, x1, y1, x2, y2, r, col):
        ang = math.atan2(y2 - y1, x2 - x1)
        pts = []
        for cx, cy, base in ((x2, y2, ang - math.pi / 2), (x1, y1, ang + math.pi / 2)):
            for i in range(13):
                t = base + math.pi * i / 12
                pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
        self.poly(pts, col)

    def line(self, pts, r, col):
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], r, col)
        for x, y in pts:
            self.circle(x, y, r, col)

    def arc(self, cx, cy, rx, ry, a0, a1, r, col, rot=0.0):
        steps = max(12, int(abs(a1 - a0) / 5))
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts = []
        for i in range(steps + 1):
            t = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.line(pts, r, col)

    def blob(self, cx, cy, rx, ry, col, seed=1, wobble=0.16, rot=0.0):
        """Organic closed blob: radius modulated by a few harmonics."""
        rng = random.Random(seed)
        harm = [(rng.uniform(0.4, 1.0), rng.uniform(0, 6.28), k) for k in (2, 3, 5)]
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts = []
        for i in range(72):
            t = 2 * math.pi * i / 72
            f = 1.0 + wobble * sum(a * math.sin(k * t + p) for a, p, k in harm) / 2.2
            ex, ey = rx * f * math.cos(t), ry * f * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.poly(pts, col)
        return pts

    def downscale_png(self):
        """Box downsample by SS and encode PNG bytes."""
        s, w, h = self.ss, self.w // self.ss, self.h // self.ss
        raw = bytearray()
        src = self.px
        stride = self.w * 3
        for y in range(h):
            raw.append(0)
            rows = [src[(y * s + dy) * stride:(y * s + dy) * stride + self.w * 3]
                    for dy in range(s)]
            for x in range(w):
                for c in range(3):
                    total = 0
                    for dy in range(s):
                        base = x * s * 3 + c
                        for dx in range(s):
                            total += rows[dy][base + dx * 3]
                    raw.append(total // (s * s))
        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


# Palette: warm bakery, teal robot, coral accents, golden loaf.
CREAM = hexcol("f7e3c2"); PEACH = hexcol("f2c894"); WALL = hexcol("eebd8d")
GLOW = hexcol("fff3d6"); WOOD = hexcol("a9713f"); WOOD_D = hexcol("7e5027")
WOOD_L = hexcol("c98d52"); TEAL = hexcol("3d8f8a"); TEAL_D = hexcol("2b6a66")
TEAL_L = hexcol("7fc4bb"); FACE = hexcol("20343b"); EYE = hexcol("ffd75e")
CORAL = hexcol("e85d4a"); CORAL_D = hexcol("c24334"); APRON = hexcol("fdf6e9")
FLOUR = hexcol("fffdf6"); FLOUR_SH = hexcol("ead9bd")
CRUST = hexcol("c47b33"); CRUST_D = hexcol("9a5a22"); CRUST_L = hexcol("e5a558")
SCORE = hexcol("f6ddae"); INK = hexcol("4a2f1d")


def star(c, cx, cy, r, col):
    pts = []
    for i in range(8):
        t = math.pi * i / 4 - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(t), cy + rad * math.sin(t)))
    c.poly(pts, col)


def draw():
    c = Canvas(W, H, SS)
    rng = random.Random(20261215)

    # Warm kitchen wall, lighter toward the top.
    for y in range(0, H, 4):
        c.rrect(W / 2, y + 2, W + 8, 6, 0, mix(CREAM, PEACH, y / H))
    # Big arched window of morning light behind the hero: a halo.
    c.rrect(512, 470, 700, 900, 330, mix(GLOW, PEACH, 0.35))
    c.rrect(512, 470, 640, 840, 300, GLOW)
    c.rrect(512, 470, 560, 760, 260, mix(GLOW, hexcol("ffe9b8"), 0.55))
    for x in (512,):
        c.capsule(x, 95, x, 845, 7, mix(PEACH, WOOD_L, 0.4))
    # Side shelves with jars, kept quiet so the silhouette stays clean.
    for sx, sy in ((92, 300), (932, 300)):
        c.rrect(sx, sy + 62, 150, 14, 6, WOOD)
        for dx, hh, col in ((-42, 58, TEAL_L), (0, 76, CORAL), (42, 50, hexcol("e9b44c"))):
            c.rrect(sx + dx, sy + 62 - hh / 2, 34, hh, 9, col)
            c.rrect(sx + dx, sy + 58 - hh, 38, 12, 5, WOOD_D)
    # Hanging lamp glow, top corners.
    for lx in (110, 914):
        c.capsule(lx, 0, lx, 92, 4, WOOD_D)
        c.ellipse(lx, 118, 52, 30, CORAL, a0=180, a1=360)
        c.circle(lx, 126, 15, EYE)

    # Counter the crate stands on.
    c.rrect(512, 972, 1100, 130, 0, WOOD)
    c.rrect(512, 918, 1100, 26, 10, WOOD_L)
    for x in range(60, 1024, 128):
        c.capsule(x, 940, x - 18, 1024, 3, WOOD_D)

    # Tipped flour sack, right, with its spill: the fight already lost.
    c.blob(858, 918, 118, 30, FLOUR, seed=7, wobble=0.22)
    c.blob(858, 910, 88, 22, hexcol("ffffff"), seed=8, wobble=0.2)
    c.rrect(872, 842, 128, 150, 26, hexcol("e8d3ac"), rot=24)
    c.rrect(872, 842, 128, 150, 26, hexcol("e8d3ac"), rot=24)
    c.rrect(838, 782, 96, 34, 14, hexcol("d9bd8a"), rot=24)
    c.ellipse(884, 852, 36, 44, hexcol("d9bd8a"), rot=24)
    c.ellipse(884, 852, 27, 35, hexcol("fdf6e9"), rot=24)
    c.capsule(884, 824, 884, 882, 4, hexcol("c98d2e"))
    for wy in (838, 852, 866):
        c.ellipse(872, wy, 13, 7, hexcol("e9b44c"), rot=-38)
        c.ellipse(896, wy, 13, 7, hexcol("e9b44c"), rot=38)
    # Flour footprints wandering in from the left.
    for fx, fy, fr in ((120, 958, -18), (196, 936, 14), (272, 960, -14), (340, 940, 12)):
        c.ellipse(fx, fy, 26, 12, FLOUR, rot=fr)
        for toe in (-14, 0, 14):
            c.circle(fx + toe, fy - 16, 6, FLOUR)

    # Crate the tiny robot stands on to reach its own triumph.
    c.ellipse(462, 930, 230, 26, mix(WOOD, INK, 0.35))
    c.rrect(455, 872, 380, 128, 12, WOOD_L)
    c.rrect(455, 872, 380, 128, 12, WOOD_L)
    for yy in (832, 872, 912):
        c.capsule(272, yy, 638, yy, 4, WOOD_D)
    for xx in (292, 618):
        c.rrect(xx, 872, 30, 128, 8, WOOD)
    c.ellipse(455, 874, 52, 30, mix(WOOD_L, CREAM, 0.35))
    c.arc(455, 874, 34, 18, 0, 360, 4, WOOD_D)

    # Arms reaching up to the board (drawn first, body covers shoulders).
    c.line([(368, 640), (238, 516), (322, 402)], 27, TEAL_D)
    c.line([(368, 640), (238, 516), (322, 402)], 20, TEAL)
    c.line([(552, 622), (648, 492), (688, 330)], 27, TEAL_D)
    c.line([(552, 622), (648, 492), (688, 330)], 20, TEAL)
    c.circle(238, 516, 30, TEAL_L)
    c.circle(648, 492, 30, TEAL_L)

    # Legs: one planted on the crate, one kicked out for balance.
    c.line([(420, 790), (414, 824)], 24, TEAL_D)
    c.line([(512, 782), (606, 742), (664, 776)], 24, TEAL_D)
    c.ellipse(414, 822, 52, 24, CORAL_D, rot=-6)
    c.ellipse(414, 814, 52, 24, CORAL, rot=-6)
    c.ellipse(678, 788, 54, 25, CORAL_D, rot=32)
    c.ellipse(670, 780, 54, 25, CORAL, rot=32)
    c.rrect(414, 800, 56, 16, 7, APRON, rot=-6)
    c.rrect(652, 764, 56, 16, 7, APRON, rot=32)

    # Body leaning left, against the loaf's lean.
    c.rrect(462, 706, 268, 252, 74, TEAL_D, rot=-8)
    c.rrect(454, 698, 268, 252, 74, TEAL, rot=-8)
    c.ellipse(392, 640, 62, 92, TEAL_L, rot=-18)
    # Apron, dusted and proud of it.
    c.poly([(386, 632), (540, 612), (566, 796), (540, 824), (398, 830), (368, 800)], APRON)
    c.capsule(402, 630, 438, 586, 11, CORAL)
    c.capsule(524, 614, 500, 576, 11, CORAL)
    c.rrect(470, 646, 150, 26, 12, CORAL, rot=-5)
    c.rrect(472, 772, 104, 66, 14, hexcol("f3e5c8"), rot=-4)
    c.capsule(500, 748, 532, 692, 8, WOOD)          # spoon handle in pocket
    c.ellipse(538, 682, 17, 24, WOOD_L, rot=28)
    # Flour handprint slapped on the apron.
    c.ellipse(428, 722, 24, 28, FLOUR_SH, rot=-12)
    for fx, fy in ((404, 694), (422, 686), (442, 688), (456, 700)):
        c.capsule(428, 714, fx, fy, 7, FLOUR_SH)
    c.blob(530, 716, 34, 22, FLOUR, seed=11, wobble=0.3)
    c.blob(398, 806, 40, 18, FLOUR, seed=12, wobble=0.3)

    # Head: big, round, hopeful. Tilted with the lean.
    c.circle(282, 528, 34, TEAL_D)                   # ear knobs
    c.circle(282, 528, 20, CORAL)
    c.circle(574, 492, 34, TEAL_D)
    c.circle(574, 492, 20, CORAL)
    c.line([(430, 408), (404, 352), (356, 330)], 9, TEAL_D)   # bent antenna
    star(c, 344, 326, 26, hexcol("e9b44c"))
    c.ellipse(428, 522, 158, 132, TEAL_D, rot=-7)
    c.ellipse(420, 514, 158, 132, TEAL, rot=-7)
    c.ellipse(356, 448, 74, 44, TEAL_L, rot=-24)
    # Flour dusted all over the top of its head, like a wig.
    c.blob(372, 416, 88, 40, FLOUR, seed=21, wobble=0.28, rot=-10)
    c.blob(478, 404, 62, 30, FLOUR, seed=22, wobble=0.3, rot=6)
    c.blob(312, 470, 34, 48, FLOUR, seed=23, wobble=0.3)
    # Face screen.
    c.rrect(428, 530, 238, 172, 62, FACE, rot=-7)
    c.rrect(428, 530, 238, 172, 62, FACE, rot=-7)
    c.ellipse(368, 474, 66, 30, mix(FACE, TEAL_L, 0.35), rot=-16)
    # One wide glowing eye, one squinting shut with pride.
    c.circle(372, 516, 34, mix(EYE, CORAL, 0.25))
    c.circle(372, 516, 27, EYE)
    c.circle(362, 505, 9, hexcol("ffffff"))
    c.arc(488, 524, 34, 22, 185, 355, 9, EYE, rot=-7)
    c.arc(372, 466, 36, 16, 200, 340, 7, EYE, rot=-7)   # raised brow
    c.arc(488, 472, 34, 15, 195, 345, 7, EYE, rot=-7)
    # Open grin with a tongue, rosy cheeks, flour smudge.
    c.ellipse(430, 582, 40, 30, hexcol("7a2e2e"), rot=-7, a0=0, a1=180)
    c.ellipse(430, 596, 24, 13, hexcol("f28b82"), rot=-7, a0=0, a1=180)
    c.ellipse(330, 572, 30, 18, CORAL, rot=-10)
    c.ellipse(528, 552, 30, 18, CORAL, rot=-10)
    c.blob(522, 592, 26, 15, FLOUR, seed=24, wobble=0.35)

    # Left forearm in front of the head edge, so both arms read clearly.
    c.line([(238, 516), (322, 402)], 20, TEAL)
    c.circle(238, 516, 29, TEAL_L)
    c.blob(262, 470, 20, 30, FLOUR, seed=25, wobble=0.3)

    # The board, tilted like a seesaw the loaf is winning.
    c.line([(238, 424), (806, 306)], 17, WOOD_D)
    c.line([(238, 416), (806, 298)], 17, WOOD_L)
    c.capsule(300, 404, 740, 313, 3, WOOD)
    c.capsule(330, 420, 700, 344, 3, WOOD)

    # The loaf: huge, lopsided, leaning right like a proud tower.
    c.ellipse(548, 316, 258, 30, mix(WOOD_L, INK, 0.3), rot=-12)
    c.blob(556, 222, 272, 142, CRUST_D, seed=31, wobble=0.13, rot=-13)
    c.circle(748, 156, 108, CRUST_D)                  # the tall lopsided shoulder
    c.blob(548, 212, 272, 142, CRUST, seed=31, wobble=0.13, rot=-13)
    c.circle(740, 146, 108, CRUST)
    c.blob(478, 168, 176, 84, CRUST_L, seed=32, wobble=0.14, rot=-16)
    c.circle(706, 128, 46, mix(CRUST, CRUST_L, 0.55))
    c.blob(420, 292, 150, 52, mix(CRUST, CRUST_D, 0.45), seed=33, wobble=0.16, rot=-10)
    # Pale score slashes opening along the lean.
    for sx, sy, sr in ((408, 196, 62), (540, 158, 74), (668, 122, 60)):
        c.ellipse(sx, sy, sr, 17, SCORE, rot=-32)
        c.ellipse(sx, sy - 4, sr - 14, 9, hexcol("fff0cf"), rot=-32)
    # Flour dusting and baked speckles.
    c.blob(452, 126, 62, 18, FLOUR, seed=41, wobble=0.3, rot=-14)
    c.blob(640, 100, 46, 15, FLOUR, seed=42, wobble=0.3, rot=-10)
    for _ in range(90):
        t = rng.uniform(0, 6.283); rr = math.sqrt(rng.uniform(0, 1))
        x = 548 + 240 * rr * math.cos(t); y = 212 + 118 * rr * math.sin(t)
        c.circle(x, y - (x - 548) * 0.22, rng.uniform(2, 5),
                 CRUST_D if rng.random() < 0.6 else SCORE)
    # Steam curls of fresh bread.
    for sx, sy in ((392, 66), (560, 44), (716, 36)):
        c.arc(sx, sy, 20, 26, 90, 300, 5, hexcol("fff8ea"))
        c.arc(sx + 24, sy - 22, 14, 19, 90, 300, 4, hexcol("fff8ea"))

    # Mittens gripping the board edge.
    for hx, hy in ((322, 402), (688, 326)):
        c.circle(hx, hy, 34, TEAL_D)
        c.circle(hx, hy - 4, 30, TEAL_L)
        c.blob(hx - 8, hy - 16, 22, 13, FLOUR, seed=int(hx), wobble=0.3)
        for fx in (-16, 0, 16):
            c.capsule(hx + fx, hy - 24, hx + fx, hy - 6, 6, TEAL_D)

    # Flour cloud bursting at the planted foot, dust in the air.
    c.ellipse(404, 820, 54, 25, CORAL_D, rot=-6)
    c.ellipse(404, 812, 54, 25, CORAL, rot=-6)
    c.rrect(404, 798, 56, 15, 7, APRON, rot=-6)
    for cx, cy, r in ((300, 856, 40), (552, 852, 44), (262, 876, 32)):
        c.blob(cx, cy, r * 0.9, r * 0.55, FLOUR, seed=int(cx), wobble=0.3)
    for _ in range(70):
        x = rng.uniform(90, 940); y = rng.uniform(70, 880)
        if 250 < x < 800 and 60 < y < 420:
            continue
        c.circle(x, y, rng.uniform(2, 5), FLOUR)
    for sx, sy, sr in ((196, 210, 20), (856, 196, 24), (792, 452, 16), (168, 560, 15)):
        star(c, sx, sy, sr, hexcol("e9b44c"))
    return c


def main():
    png = draw().downscale_png()
    out = "/output/entry.png"
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(png)
    except OSError:
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "entry.png")
        with open(out, "wb") as fh:
            fh.write(png)
    print(out, len(png))


if __name__ == "__main__":
    main()
