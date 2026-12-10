#!/usr/bin/env python3
"""Generate the GENTOO wordmark shown on the login and lock screens and by the
screensaver.

    tools/gen-gentoo-wordmark.py [--text]

Writes gui-apps/omarchy/files/gentoo-wordmark.png, which replaces the OMARCHY
logo.png of Omarchy's SDDM theme, and gentoo-wordmark.txt, the same grid in
half blocks, which replaces Omarchy's logo.txt: the screensaver's text is
seeded from it, and its Restore Default copies it again. --text only prints
the text.

Omarchy's wordmark (logo.svg) is its logo.txt drawn as pixels: one cell per
character column, two cells per text row (the letters come from the "Delta
Corps Priest 1" figlet font, with 3-cell counters and 1-cell spurs). The grid
has 19 rows: row 0 holds spikes above the cap height (M's, here N's and T's),
rows 1-16 the letters, rows 17-18 descenders. O is copied from Omarchy's logo;
G, E, N and T follow the figlet font's letters under the same rules.
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

CELL = 10                 # px per grid cell; Omarchy's logo.png uses ~9.9
COLOR = (0xA8, 0xCD, 0x76, 0xFF)  # fill of Omarchy's logo.png
GAP = 2                   # empty columns between letters; spurs reach into it
ROWS = 19
FILES = Path(__file__).resolve().parent.parent / "gui-apps/omarchy/files"

# (spur columns left of the letter body, rows). "#" is a filled cell.
_ = "........."
GLYPHS = {
    "G": (1, [
        "." + _,
        "...#####..",
        "..#######.",
        ".###...###",
        ".###...###",
        ".###...##.",
        ".###...#..",
        ".###......",
        "####.####.",
        "####.#####",
        ".###...###",
        ".###...###",
        ".###...###",
        ".###...###",
        ".###...###",
        ".########.",
        ".#######..",
        "." + _,
        "." + _,
    ]),
    "E": (1, [
        "." + _,
        "...#######",
        "..########",
        ".###...###",
        ".###...###",
        ".###...##.",
        ".###...#..",
        ".###......",
        "#######...",
        "#######...",
        ".###......",
        ".###...#..",
        ".###...##.",
        ".###...###",
        ".###...###",
        ".#########",
        ".#########",
        "." + _,
        "." + _,
    ]),
    "N": (0, [
        "###......",
        "#######..",
        "########.",
        *["###...###"] * 12,
        ".##...##.",
        "..#...#..",
        _,
        _,
    ]),
    "T": (0, [
        "...###...",
        "#########",
        "#########",
        *["...###..."] * 14,
        _,
        _,
    ]),
    "O": (0, [
        _,
        "..#####..",
        ".#######.",
        *["###...###"] * 12,
        ".#######.",
        "..#####..",
        _,
        _,
    ]),
}


def layout(word):
    lead = GLYPHS[word[0]][0]
    width = lead + sum(len(rows[0]) - spur for spur, rows in map(GLYPHS.get, word))
    width += GAP * (len(word) - 1)
    grid = [[False] * width for _ in range(ROWS)]
    x = lead
    for spur, rows in map(GLYPHS.get, word):
        assert len(rows) == ROWS and len({len(r) for r in rows}) == 1
        for y, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch == "#":
                    grid[y][x - spur + i] = True
        x += len(rows[0]) - spur + GAP
    return grid


def png(grid, path):
    im = Image.new("RGBA", (len(grid[0]) * CELL, ROWS * CELL), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    for y, row in enumerate(grid):
        for x, filled in enumerate(row):
            if filled:
                draw.rectangle([x * CELL, y * CELL, (x + 1) * CELL - 1, (y + 1) * CELL - 1], fill=COLOR)
    im.save(path, optimize=True)


def text(grid):
    # logo.txt's first text row only has a lower half (grid row 0).
    rows = [[False] * len(grid[0])] + grid
    while not any(rows[-1]):
        rows.pop()
    if len(rows) % 2:
        rows.append([False] * len(grid[0]))
    blocks = {(False, False): " ", (True, False): "▀", (False, True): "▄", (True, True): "█"}
    return "\n".join(
        "".join(blocks[top, bottom] for top, bottom in zip(rows[i], rows[i + 1])).rstrip()
        for i in range(0, len(rows), 2)
    )


if __name__ == "__main__":
    grid = layout("GENTOO")
    if sys.argv[1:] == ["--text"]:
        print(text(grid))
    else:
        png(grid, FILES / "gentoo-wordmark.png")
        print(f"wrote {FILES / 'gentoo-wordmark.png'} ({len(grid[0]) * CELL}x{ROWS * CELL})")
        (FILES / "gentoo-wordmark.txt").write_text(text(grid) + "\n", encoding="utf-8")
        print(f"wrote {FILES / 'gentoo-wordmark.txt'} ({len(grid[0])} columns)")
