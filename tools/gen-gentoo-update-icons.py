#!/usr/bin/env python3
"""Generate gentoo-update's tray and app icons from the Gentoo glyph in
Symbols Nerd Font (nf-linux-gentoo, U+F30D).

    tools/gen-gentoo-update-icons.py app-portage/gentoo-update/files/icons

Tray icons are "-symbolic" SVGs in one flat color, which the Omarchy bar
recolors to the theme's foreground; each state is told apart by the shape of
its badge (bottom right), not by color. A masked ring of empty space separates
the badge from the logo. They are written flat (<name>.svg, for the item's
IconThemePath: Quickshell hands that to Qt as a fallback search path, which
only looks for flat files) and under hicolor/scalable/apps for the icon theme.
The app icon (launcher, notifications) is the glyph on Gentoo purple.
"""

import sys
from pathlib import Path

import cairo

GLYPH = ""
FONT = "Symbols Nerd Font Mono"
# Badge geometry in the 16-unit canvas: centre, badge radius, cleared radius.
# Sized for Omarchy's tray, which draws icons at about 12 px.
BX, BY, BR, CR = 11.6, 11.6, 4.4, 5.8
FILL = "#dddaec"  # Gentoo lilac; hosts recolor symbolic icons


def glyph_outline():
    """The glyph's outline as SVG path data, scaled into a 16x16 box."""
    surf = cairo.RecordingSurface(cairo.CONTENT_ALPHA, None)
    cr = cairo.Context(surf)
    cr.select_font_face(FONT)
    cr.set_font_size(1000)
    cr.move_to(0, 0)
    cr.text_path(GLYPH)
    x1, y1, x2, y2 = cr.path_extents()
    if x2 - x1 < 1:
        sys.exit(f"{FONT} has no U+{ord(GLYPH):04X} glyph")
    scale = 15.0 / max(x2 - x1, y2 - y1)
    ox = (16 - (x2 - x1) * scale) / 2 - x1 * scale
    oy = (16 - (y2 - y1) * scale) / 2 - y1 * scale
    parts = []
    for kind, pts in cr.copy_path():
        xy = [(pts[i] * scale + ox, pts[i + 1] * scale + oy) for i in range(0, len(pts), 2)]
        if kind == cairo.PATH_MOVE_TO:
            parts.append("M%.3f %.3f" % xy[0])
        elif kind == cairo.PATH_LINE_TO:
            parts.append("L%.3f %.3f" % xy[0])
        elif kind == cairo.PATH_CURVE_TO:
            parts.append("C%.3f %.3f %.3f %.3f %.3f %.3f" % (*xy[0], *xy[1], *xy[2]))
        elif kind == cairo.PATH_CLOSE_PATH:
            parts.append("Z")
    return "".join(parts)


def f(*nums):
    return " ".join("%.2f" % n for n in nums)


def badge_available():
    return f'<circle cx="{BX}" cy="{BY}" r="{BR}"/>'


def badge_updating():
    # Down arrow: shaft and head.
    return (f'<rect x="{BX - 1.25:.2f}" y="{BY - 4.4:.2f}" width="2.5" height="4.2"/>'
            f'<path d="M{f(BX - 3.9, BY - 0.8)} L{f(BX + 3.9, BY - 0.8)} L{f(BX, BY + 4.3)} Z"/>')


def badge_paused():
    return (f'<rect x="{BX - 3.1:.2f}" y="{BY - 3.9:.2f}" width="2.3" height="7.8"/>'
            f'<rect x="{BX + 0.8:.2f}" y="{BY - 3.9:.2f}" width="2.3" height="7.8"/>')


def badge_error():
    return (f'<rect x="{BX - 1.25:.2f}" y="{BY - 4.4:.2f}" width="2.5" height="5.3"/>'
            f'<circle cx="{BX}" cy="{BY + 3.1:.2f}" r="1.35"/>')


def badge_checking():
    # A hollow ring, against the filled dot of "updates available".
    return f'<circle cx="{BX}" cy="{BY}" r="{BR - 1.0:.2f}" fill="none" stroke="{FILL}" stroke-width="2.0"/>'


STATES = {
    "gentoo-update-symbolic": None,
    "gentoo-update-available-symbolic": badge_available,
    "gentoo-update-updating-symbolic": badge_updating,
    "gentoo-update-paused-symbolic": badge_paused,
    "gentoo-update-error-symbolic": badge_error,
    "gentoo-update-checking-symbolic": badge_checking,
}


def tray_icon(d, badge):
    if badge is None:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">\n'
                f'  <path fill="{FILL}" d="{d}"/>\n</svg>\n')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">\n'
            f'  <defs>\n'
            f'    <mask id="cut" maskUnits="userSpaceOnUse" x="0" y="0" width="16" height="16">\n'
            f'      <rect width="16" height="16" fill="#fff"/>\n'
            f'      <circle cx="{BX}" cy="{BY}" r="{CR}" fill="#000"/>\n'
            f'    </mask>\n'
            f'  </defs>\n'
            f'  <path fill="{FILL}" mask="url(#cut)" d="{d}"/>\n'
            f'  <g fill="{FILL}">{badge()}</g>\n'
            f'</svg>\n')


def app_icon(d):
    # The 16-unit glyph centred on a 64-unit purple rounded square.
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#61538d"/>
      <stop offset="1" stop-color="#54487a"/>
    </linearGradient>
  </defs>
  <rect x="2" y="2" width="60" height="60" rx="14" fill="url(#bg)"/>
  <path transform="translate(12 12) scale(2.5)" fill="#dddaec" d="{d}"/>
</svg>
"""


def main(outdir):
    outdir = Path(outdir)
    scalable = outdir / "hicolor" / "scalable" / "apps"
    scalable.mkdir(parents=True, exist_ok=True)
    d = glyph_outline()
    for name, badge in STATES.items():
        svg = tray_icon(d, badge)
        (outdir / f"{name}.svg").write_text(svg)
        (scalable / f"{name}.svg").write_text(svg)
    (scalable / "gentoo-update.svg").write_text(app_icon(d))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
