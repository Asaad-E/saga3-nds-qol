"""Compact minimap enemy marker sprite patch for SaGa 3 (NDS, EN v2.0.830 Beta).

Patches `data/menu/field/mark.NCGR` (4bpp, 16x16 1D OAM cells, 128 B/cell):
  - Cell 15 (Anim 15, offset 0x07B0): normal minimap enemy dot (8 px -> crisp centered 4 px diameter)
  - Cell 13 (Anim 13, offset 0x06B0): alternate 8 px enemy dot (8 px -> crisp centered 4 px diameter)
  - Cell 14 (Anim 14, offset 0x0730): big/strong minimap enemy dot (12 px -> crisp centered 6 px diameter)

Uses the exact existing `mark.NCLR` palette indices:
  0 = transparent, 3 = dark outline, 5 = white core glint, 7 = bright red-orange,
  8 = bright orange, 9 = bright yellow.
"""

from __future__ import annotations

MINIMAP_MARK_FILE = 'data/menu/field/mark.NCGR'
CELL_13_OFFSET = 0x06B0
CELL_14_OFFSET = 0x0730
CELL_15_OFFSET = 0x07B0
CELL_BYTES_16X16_4BPP = 128


def _encode_16x16_4bpp(rows: list[str]) -> bytes:
    """Encode 16 strings of 16 hex/dot characters into a 128-byte 1D-OAM 4bpp cell."""
    assert len(rows) == 16 and all(len(r) == 16 for r in rows)
    grid = [[0 if ch == '.' else int(ch, 16) for ch in row] for row in rows]
    out = bytearray()
    for tx, ty in ((0, 0), (8, 0), (0, 8), (8, 8)):
        for r in range(8):
            for c in range(4):
                lo = grid[ty + r][tx + c * 2]
                hi = grid[ty + r][tx + c * 2 + 1]
                out.append((hi << 4) | lo)
    assert len(out) == CELL_BYTES_16X16_4BPP
    return bytes(out)


VANILLA_NORMAL_DOT_16X16 = _encode_16x16_4bpp(
    [
        '................',
        '................',
        '................',
        '................',
        '......3333......',
        '.....377773.....',
        '....37788773....',
        '....37899873....',
        '....37899873....',
        '....37788773....',
        '.....377773.....',
        '......3333......',
        '................',
        '................',
        '................',
        '................',
    ]
)

VANILLA_BIG_DOT_16X16 = _encode_16x16_4bpp(
    [
        '................',
        '................',
        '.....333333.....',
        '....37777773....',
        '...3777777773...',
        '..377788887773..',
        '..377889988773..',
        '..377895598773..',
        '..377895598773..',
        '..377889988773..',
        '..377788887773..',
        '...3777777773...',
        '....37777773....',
        '.....333333.....',
        '................',
        '................',
    ]
)

# Centered 4 px diameter dot (cols 6..9, rows 6..9)
COMPACT_NORMAL_DOT_4PX = _encode_16x16_4bpp(
    [
        '................',
        '................',
        '................',
        '................',
        '................',
        '................',
        '.......33.......',
        '......3783......',
        '......3893......',
        '.......33.......',
        '................',
        '................',
        '................',
        '................',
        '................',
        '................',
    ]
)

# Centered 6 px diameter big/strong enemy dot (cols 5..10, rows 5..10)
COMPACT_BIG_DOT_6PX = _encode_16x16_4bpp(
    [
        '................',
        '................',
        '................',
        '................',
        '................',
        '......3333......',
        '.....377773.....',
        '.....378973.....',
        '.....379573.....',
        '.....377773.....',
        '......3333......',
        '................',
        '................',
        '................',
        '................',
        '................',
    ]
)


def patch_minimap_enemy_dots(ncgr_bytes: bytes) -> bytes:
    """Shrink enemy dots (Cells 13, 14, 15) in `data/menu/field/mark.NCGR`."""
    buf = bytearray(ncgr_bytes)
    for cell_id, off, expected_orig, repl in (
        (13, CELL_13_OFFSET, VANILLA_NORMAL_DOT_16X16, COMPACT_NORMAL_DOT_4PX),
        (14, CELL_14_OFFSET, VANILLA_BIG_DOT_16X16, COMPACT_BIG_DOT_6PX),
        (15, CELL_15_OFFSET, VANILLA_NORMAL_DOT_16X16, COMPACT_NORMAL_DOT_4PX),
    ):
        actual = bytes(buf[off : off + CELL_BYTES_16X16_4BPP])
        if actual != expected_orig:
            raise ValueError(
                f'Unexpected vanilla bytes in {MINIMAP_MARK_FILE} Cell {cell_id} @ {off:#x}'
            )
        buf[off : off + CELL_BYTES_16X16_4BPP] = repl
    return bytes(buf)
