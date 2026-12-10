#!/usr/bin/env python3
"""Draws the vehicle icons (plane, heli, glider) as white silhouettes, nose up, 128x128.

    python3 tools/make_icons.py icons/

The app tints them with the climb/descent color and rotates them to the heading.
"""
import os
import sys

from PIL import Image, ImageDraw

SIZE = 128
SS = 4  # supersampling for smooth edges


def canvas():
    im = Image.new("L", (SIZE * SS, SIZE * SS), 0)
    return im, ImageDraw.Draw(im)


def P(points):
    return [(x * SS, y * SS) for x, y in points]


def finish(im, path):
    a = im.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    out.putalpha(a)
    out.save(path)


def plane(path):
    im, d = canvas()
    d.rounded_rectangle(P([(57, 8), (71, 118)]), radius=7 * SS, fill=255)            # fuselage
    d.polygon(P([(64, 44), (120, 76), (120, 86), (64, 70), (8, 86), (8, 76)]), fill=255)  # wings
    d.polygon(P([(64, 98), (92, 114), (92, 121), (64, 114), (36, 121), (36, 114)]), fill=255)  # tail
    finish(im, path)


def heli(path):
    im, d = canvas()
    w = 7 * SS
    d.line(P([(20, 20), (108, 108)]), fill=255, width=w)                            # rotor
    d.line(P([(108, 20), (20, 108)]), fill=255, width=w)
    d.ellipse(P([(44, 38), (84, 88)]), fill=255)                                    # cabin
    d.rectangle(P([(60, 86), (68, 120)]), fill=255)                                 # tail boom
    d.rectangle(P([(50, 114), (78, 121)]), fill=255)                                # tail rotor
    finish(im, path)


def glider(path):
    im, d = canvas()
    d.rounded_rectangle(P([(59, 10), (69, 120)]), radius=5 * SS, fill=255)           # fuselage
    d.polygon(P([(64, 46), (124, 54), (124, 60), (64, 58), (4, 60), (4, 54)]), fill=255)  # long thin wings
    d.polygon(P([(64, 108), (86, 112), (86, 117), (64, 116), (42, 117), (42, 112)]), fill=255)  # tail
    finish(im, path)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "icons"
    os.makedirs(out, exist_ok=True)
    for name, fn in (("plane", plane), ("heli", heli), ("glider", glider)):
        fn(os.path.join(out, f"{name}.png"))
        print(os.path.join(out, f"{name}.png"))
