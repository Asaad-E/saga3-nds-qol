"""Configurable minimap enemy marker dot radius patch for SaGa 3 (NDS, EN v2.0.830 Beta).

Patches `data/menu/field/mark.NCGR` (4bpp, 16x16 1D OAM cells, 128 B/cell):
  - Cells 13 & 15 (offsets 0x06B0, 0x07B0): normal minimap enemy dots
    (vanilla radius 4 px / diameter 8 px -> `radius_px` in 0.5..4.0 px, 0.5 px steps)
  - Cell 14 (offset 0x0730): big/strong minimap enemy dot
    (vanilla radius 6 px / diameter 12 px -> proportionally scaled)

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
VANILLA_ENEMY_DOT_RADIUS = 4.0
VANILLA_ENEMY_DOT_SIZE = 8


def radius_to_diameter_px(radius_px: int | float) -> int:
    """Convert a pixel radius (0.5..4.0 in 0.5 px steps) to integer pixel diameter (1..8)."""
    if isinstance(radius_px, bool) or not isinstance(radius_px, (int, float)):
        raise ValueError(
            f'minimap_enemy_dot_radius must be 0.5..4.0 in 0.5 px steps, got {radius_px!r}'
        )
    d2 = float(radius_px) * 2.0
    if not d2.is_integer() or not (1 <= int(d2) <= 8):
        raise ValueError(
            f'minimap_enemy_dot_radius must be 0.5..4.0 in 0.5 px steps, got {radius_px!r}'
        )
    return int(d2)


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


def _center_pattern_16x16(pattern: list[str]) -> bytes:
    """Center a `d x d` pixel-art pattern inside a 16x16 4bpp cell."""
    h = len(pattern)
    w = len(pattern[0])
    top = (16 - h) // 2
    left = (16 - w) // 2
    rows = ['.' * 16 for _ in range(16)]
    for r, line in enumerate(pattern):
        row = ['.'] * 16
        for c, ch in enumerate(line):
            row[left + c] = ch
        rows[top + r] = ''.join(row)
    return _encode_16x16_4bpp(rows)


# Handcrafted centered normal enemy dot patterns (1..8 px)
NORMAL_DOT_PATTERNS: dict[int, list[str]] = {
    1: [
        '7',
    ],
    2: [
        '78',
        '89',
    ],
    3: [
        '373',
        '797',
        '373',
    ],
    4: [
        '.33.',
        '3783',
        '3893',
        '.33.',
    ],
    5: [
        '.333.',
        '37773',
        '37983',
        '37873',
        '.333.',
    ],
    6: [
        '.3333.',
        '377773',
        '378973',
        '379873',
        '377773',
        '.3333.',
    ],
    7: [
        '..333..',
        '.37773.',
        '3778773',
        '3789873',
        '3778773',
        '.37773.',
        '..333..',
    ],
    8: [
        '..3333..',
        '.377773.',
        '37788773',
        '37899873',
        '37899873',
        '37788773',
        '.377773.',
        '..3333..',
    ],
}

# Proportionally scaled big/strong enemy dot (Cell 14, vanilla 12 px) keyed by normal diameter 1..8
BIG_DOT_SIZES: dict[int, int] = {
    1: 2,
    2: 3,
    3: 5,
    4: 6,
    5: 8,
    6: 9,
    7: 10,
    8: 12,
}

BIG_DOT_PATTERNS: dict[int, list[str]] = {
    2: [
        '78',
        '85',
    ],
    3: [
        '373',
        '757',
        '373',
    ],
    5: [
        '.333.',
        '37873',
        '38583',
        '37873',
        '.333.',
    ],
    6: [
        '.3333.',
        '377773',
        '378973',
        '379573',
        '377773',
        '.3333.',
    ],
    8: [
        '..3333..',
        '.377773.',
        '37788773',
        '37855873',
        '37855873',
        '37788773',
        '.377773.',
        '..3333..',
    ],
    9: [
        '..33333..',
        '.3777773.',
        '377888773',
        '378959873',
        '378555873',
        '378959873',
        '377888773',
        '.3777773.',
        '..33333..',
    ],
    10: [
        '...3333...',
        '.33777733.',
        '.37788773.',
        '3778998773',
        '3789559873',
        '3789559873',
        '3778998773',
        '.37788773.',
        '.33777733.',
        '...3333...',
    ],
    12: [
        '...333333...',
        '..37777773..',
        '.3777777773.',
        '377788887773',
        '377889988773',
        '377895598773',
        '377895598773',
        '377889988773',
        '377788887773',
        '.3777777773.',
        '..37777773..',
        '...333333...',
    ],
}

VANILLA_NORMAL_DOT_16X16 = _center_pattern_16x16(NORMAL_DOT_PATTERNS[VANILLA_ENEMY_DOT_SIZE])
VANILLA_BIG_DOT_16X16 = _center_pattern_16x16(BIG_DOT_PATTERNS[BIG_DOT_SIZES[VANILLA_ENEMY_DOT_SIZE]])


def big_dot_size_for(radius_px: int | float) -> int:
    """Return the big/strong enemy dot diameter (px) for the given normal dot radius."""
    return BIG_DOT_SIZES[radius_to_diameter_px(radius_px)]


def big_dot_radius_for(radius_px: int | float) -> float:
    """Return the big/strong enemy dot radius (px) for the given normal dot radius."""
    return big_dot_size_for(radius_px) / 2.0


def build_enemy_dot_cells(radius_px: int | float) -> tuple[bytes, bytes]:
    """Return `(normal_cell_128b, big_cell_128b)` for the given normal dot radius (0.5..4.0 px)."""
    diameter_px = radius_to_diameter_px(radius_px)
    normal = _center_pattern_16x16(NORMAL_DOT_PATTERNS[diameter_px])
    big = _center_pattern_16x16(BIG_DOT_PATTERNS[BIG_DOT_SIZES[diameter_px]])
    return normal, big


def patch_minimap_enemy_dots(ncgr_bytes: bytes, radius_px: int | float) -> bytes:
    """Resize enemy dots (Cells 13, 14, 15) in `data/menu/field/mark.NCGR`."""
    normal_cell, big_cell = build_enemy_dot_cells(radius_px)
    buf = bytearray(ncgr_bytes)
    for cell_id, off, expected_orig, repl in (
        (13, CELL_13_OFFSET, VANILLA_NORMAL_DOT_16X16, normal_cell),
        (14, CELL_14_OFFSET, VANILLA_BIG_DOT_16X16, big_cell),
        (15, CELL_15_OFFSET, VANILLA_NORMAL_DOT_16X16, normal_cell),
    ):
        actual = bytes(buf[off : off + CELL_BYTES_16X16_4BPP])
        if actual != expected_orig:
            raise ValueError(
                f'Unexpected vanilla bytes in {MINIMAP_MARK_FILE} Cell {cell_id} @ {off:#x}'
            )
        buf[off : off + CELL_BYTES_16X16_4BPP] = repl
    return bytes(buf)
