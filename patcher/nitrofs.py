"""NitroFS, NFTR font metrics, LZ11 compression, and DCPB/NIDX/MSB parsers for SaGa 3 (NDS)."""

from __future__ import annotations

import struct
from collections import defaultdict


def crc16_nds(data: bytes) -> int:
    """Compute standard Nintendo DS header CRC-16 (Modbus polynomial 0xA001, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def parse_overlay_table(rom: bytes) -> list[dict[str, int]]:
    """Parse the ARM9 overlay table (OVT9) entries from an NDS ROM."""
    fat_off, _fat_sz = struct.unpack_from('<2I', rom, 0x48)
    ovt9_off, ovt9_sz = struct.unpack_from('<2I', rom, 0x50)
    entries: list[dict[str, int]] = []
    for i in range(ovt9_sz // 32):
        ov_id, ram_addr, ram_sz, bss_sz, s_init, s_end, file_id, flags = struct.unpack_from(
            '<8I', rom, ovt9_off + i * 32
        )
        f_start, f_end = struct.unpack_from('<2I', rom, fat_off + file_id * 8)
        entries.append(
            {
                'ov_id': ov_id,
                'ram_addr': ram_addr,
                'ram_sz': ram_sz,
                'bss_sz': bss_sz,
                's_init': s_init,
                's_end': s_end,
                'file_id': file_id,
                'flags': flags,
                'rom_start': f_start,
                'rom_end': f_end,
            }
        )
    return entries


def parse_nitrofs(rom: bytes | bytearray) -> tuple[dict[str, tuple[int, int, int]], int, int]:
    """Parse NDS NitroFS FNT + FAT into {path: (file_id, offset, size)}, fat_off, fat_sz."""
    fnt_off, _fnt_sz, fat_off, fat_sz = struct.unpack_from('<IIII', rom, 0x40)
    files: dict[str, tuple[int, int, int]] = {}

    def walk_dir(dir_id: int, prefix: str) -> None:
        idx = dir_id & 0xFFF
        sub_off, first_fid, _ = struct.unpack_from('<IHH', rom, fnt_off + idx * 8)
        pos = fnt_off + sub_off
        fid = first_fid
        while True:
            t = rom[pos]
            pos += 1
            if t == 0:
                break
            is_dir = bool(t & 0x80)
            nlen = t & 0x7F
            name = bytes(rom[pos : pos + nlen]).decode('ascii', errors='replace')
            pos += nlen
            path = f'{prefix}/{name}' if prefix else name
            if is_dir:
                sub_id = struct.unpack_from('<H', rom, pos)[0]
                pos += 2
                walk_dir(sub_id, path)
            else:
                start, end = struct.unpack_from('<II', rom, fat_off + fid * 8)
                files[path] = (fid, start, end - start)
                fid += 1

    walk_dir(0xF000, '')
    return files, fat_off, fat_sz


def parse_nftr(data: bytes) -> dict[str, object]:
    """Parse an NDS NFTR font file and return glyph width/advance lookup tables."""
    pos = struct.unpack_from('<H', data, 0x0C)[0]
    finf: dict[str, int] = {}
    cwdh: dict[int, tuple[int, int, int]] = {}
    cmap: dict[int, int] = {}
    while pos < len(data):
        magic = data[pos : pos + 4]
        sz = struct.unpack_from('<I', data, pos + 4)[0]
        body = data[pos + 8 : pos + sz]
        if magic == b'FNIF':
            finf['default_advance'] = body[6]
            finf['encoding'] = body[7]
        elif magic == b'HDWC':
            first_i, last_i = struct.unpack_from('<HH', body, 0)
            o = 8
            for gi in range(first_i, last_i + 1):
                left = struct.unpack_from('<b', body, o)[0]
                width = body[o + 1]
                adv = struct.unpack_from('<b', body, o + 2)[0]
                cwdh[gi] = (left, width, adv)
                o += 3
        elif magic == b'PAMC':
            fc, lc, mtype = struct.unpack_from('<HHH', body, 0)
            if mtype == 0:
                first_g = struct.unpack_from('<H', body, 12)[0]
                for c in range(fc, lc + 1):
                    cmap[c] = first_g + (c - fc)
            elif mtype == 1:
                for i, c in enumerate(range(fc, lc + 1)):
                    g = struct.unpack_from('<H', body, 12 + i * 2)[0]
                    if g != 0xFFFF:
                        cmap[c] = g
            elif mtype == 2:
                cnt = struct.unpack_from('<H', body, 12)[0]
                for i in range(cnt):
                    c, g = struct.unpack_from('<HH', body, 14 + i * 4)
                    cmap[c] = g
        pos += sz
    return {'finf': finf, 'cwdh': cwdh, 'cmap': cmap}


def measure_px(text: str, font: dict[str, object], hspace: int = 1) -> int:
    """Measure rendered pixel width of CP932 text using parsed NFTR metrics."""
    cmap: dict[int, int] = font['cmap']  # type: ignore[assignment]
    cwdh: dict[int, tuple[int, int, int]] = font['cwdh']  # type: ignore[assignment]
    default_adv: int = font['finf']['default_advance']  # type: ignore[index]
    raw = text.encode('cp932')
    total = 0
    i = 0
    while i < len(raw):
        b0 = raw[i]
        if (0x81 <= b0 <= 0x9F) or (0xE0 <= b0 <= 0xFC):
            code = (b0 << 8) | raw[i + 1]
            i += 2
        else:
            code = b0
            i += 1
        g = cmap.get(code)
        adv = cwdh[g][2] if (g is not None and g in cwdh) else default_adv
        total += adv + hspace
    return total


def decompress_lz11(data: bytes) -> bytes:
    """Decompress Nintendo DS LZ11 (type 0x11) compressed stream."""
    if not data or data[0] != 0x11:
        raise ValueError(f'Not an LZ11 stream (magic={data[0] if data else None!r})')
    dec_len = data[1] | (data[2] << 8) | (data[3] << 16)
    pos = 4
    if dec_len == 0:
        dec_len = struct.unpack_from('<I', data, 4)[0]
        pos = 8
    out = bytearray()
    while len(out) < dec_len:
        flags = data[pos]
        pos += 1
        for bit in range(7, -1, -1):
            if len(out) >= dec_len:
                break
            if flags & (1 << bit):
                b0 = data[pos]
                pos += 1
                ind = b0 >> 4
                if ind == 0:
                    b1 = data[pos]
                    b2 = data[pos + 1]
                    pos += 2
                    length = (((b0 & 0xF) << 4) | (b1 >> 4)) + 0x11
                    disp = (((b1 & 0xF) << 8) | b2) + 1
                elif ind == 1:
                    b1 = data[pos]
                    b2 = data[pos + 1]
                    b3 = data[pos + 2]
                    pos += 3
                    length = (((b0 & 0xF) << 12) | (b1 << 4) | (b2 >> 4)) + 0x111
                    disp = (((b2 & 0xF) << 8) | b3) + 1
                else:
                    b1 = data[pos]
                    pos += 1
                    length = ind + 1
                    disp = (((b0 & 0xF) << 8) | b1) + 1
                for _ in range(length):
                    out.append(out[-disp])
            else:
                out.append(data[pos])
                pos += 1
    return bytes(out)


def compress_lz11(data: bytes) -> bytes:
    """Compress bytes into Nintendo DS LZ11 (type 0x11) format with exact round-trip verification."""
    n = len(data)
    out = bytearray()
    if n <= 0xFFFFFF:
        out.append(0x11)
        out.append(n & 0xFF)
        out.append((n >> 8) & 0xFF)
        out.append((n >> 16) & 0xFF)
    else:
        out.extend(b'\x11\x00\x00\x00')
        out.extend(struct.pack('<I', n))

    # Hash-chain greedy LZ11 encoder (window <= 4096, match len 3..0x10110)
    buckets: dict[bytes, list[int]] = defaultdict(list)
    pos = 0
    while pos < n:
        flag_pos = len(out)
        out.append(0)
        flags = 0
        for bit in range(7, -1, -1):
            if pos >= n:
                break
            best_len = 0
            best_disp = 0
            if pos + 3 <= n:
                key = data[pos : pos + 3]
                cands = buckets.get(key)
                if cands:
                    max_l = min(n - pos, 0x10110)
                    for prev in reversed(cands):
                        disp = pos - prev
                        if disp > 0x1000:
                            break
                        # Quick check before inner scan
                        if best_len >= max_l:
                            break
                        if best_len >= 3 and data[pos + best_len] != data[prev + best_len]:
                            continue
                        l = 3
                        while l < max_l and data[pos + l] == data[prev + l]:
                            l += 1
                        if l > best_len:
                            best_len = l
                            best_disp = disp
                            if best_len >= 256:
                                break
            if best_len >= 3:
                flags |= 1 << bit
                d = best_disp - 1
                if best_len <= 0x10:
                    out.append(((best_len - 1) << 4) | (d >> 8))
                    out.append(d & 0xFF)
                elif best_len <= 0x110:
                    lv = best_len - 0x11
                    out.append((lv >> 4) & 0x0F)
                    out.append(((lv & 0x0F) << 4) | (d >> 8))
                    out.append(d & 0xFF)
                else:
                    lv = best_len - 0x111
                    out.append(0x10 | ((lv >> 12) & 0x0F))
                    out.append((lv >> 4) & 0xFF)
                    out.append(((lv & 0x0F) << 4) | (d >> 8))
                    out.append(d & 0xFF)
                end_p = min(pos + best_len, n - 2)
                for p in range(pos, end_p):
                    k = data[p : p + 3]
                    lst = buckets[k]
                    lst.append(p)
                    if len(lst) > 32:
                        del lst[:-32]
                pos += best_len
            else:
                out.append(data[pos])
                if pos + 3 <= n:
                    k = data[pos : pos + 3]
                    lst = buckets[k]
                    lst.append(pos)
                    if len(lst) > 32:
                        del lst[:-32]
                pos += 1
        out[flag_pos] = flags

    # Pad to 4-byte boundary (standard Nintendo DS LZ11 convention)
    while len(out) % 4:
        out.append(0)
    res = bytes(out)
    assert decompress_lz11(res) == data, 'LZ11 compression round-trip failed!'
    return res


def parse_dcpb(raw: bytes) -> tuple[bytes, list[bytes], bool]:
    """Parse a SaGa 3 `.scripb` (LZ11-wrapped or raw DCPB). Returns (prefix_code, strings, is_lz11)."""
    is_lz11 = bool(raw) and raw[0] == 0x11
    dec = decompress_lz11(raw) if is_lz11 else raw
    if dec[:4] != b'DCPB':
        raise ValueError(f'Expected DCPB magic, got {dec[:4]!r}')
    code_sz = struct.unpack_from('<I', dec, 4)[0]
    tbl_off = 8 + code_sz
    prefix = dec[:tbl_off]
    if tbl_off >= len(dec):
        return prefix, [], is_lz11
    cnt = struct.unpack_from('<I', dec, tbl_off)[0]
    base = tbl_off + 4
    strings: list[bytes] = []
    for i in range(cnt):
        rel_off, byte_len = struct.unpack_from('<II', dec, base + i * 8)
        strings.append(dec[base + rel_off : base + rel_off + byte_len])
    return prefix, strings, is_lz11


def build_dcpb(prefix: bytes, strings: list[bytes], *, compress: bool = True) -> bytes:
    """Rebuild a SaGa 3 DCPB script (optionally re-wrapped in LZ11)."""
    out = bytearray(prefix)
    cnt = len(strings)
    out.extend(struct.pack('<I', cnt))
    # Table has cnt * 8 bytes; string data starts immediately after table (relative to base = tbl_off + 4)
    data_start_rel = cnt * 8
    cur_rel = data_start_rel
    table = bytearray()
    blob = bytearray()
    for s in strings:
        table.extend(struct.pack('<II', cur_rel, len(s)))
        blob.extend(s)
        cur_rel += len(s)
    out.extend(table)
    out.extend(blob)
    raw_dcpb = bytes(out)
    return compress_lz11(raw_dcpb) if compress else raw_dcpb


def parse_nidx(data: bytes) -> list[list[bytes]]:
    """Parse a SaGa 3 NIDX multi-field table (`NIDX` + u32 count + u32 record offsets).

    Each record is a sequence of `(u16 len, bytes[len])` fields (padded to 4 bytes).
    Trailing zero-length padding bytes at the end of a record are preserved as empty fields
    when a full 2-byte `0x0000` length sits before the next 4-byte boundary (e.g. optional 2nd column).
    """
    if data[:4] != b'NIDX':
        raise ValueError(f'Expected NIDX magic, got {data[:4]!r}')
    cnt = struct.unpack_from('<I', data, 4)[0]
    offs = list(struct.unpack_from(f'<{cnt}I', data, 8))
    offs.append(len(data))
    records: list[list[bytes]] = []
    for i in range(cnt):
        pos = offs[i]
        end = offs[i + 1]
        fields: list[bytes] = []
        while pos + 2 <= end:
            ln = struct.unpack_from('<H', data, pos)[0]
            if ln == 0:
                if end - pos <= 3 and all(b == 0 for b in data[pos:end]):
                    break
                fields.append(b'')
                pos += 2
            else:
                fields.append(data[pos + 2 : pos + 2 + ln])
                pos += 2 + ln + (ln & 1)
        records.append(fields)
    return records


def build_nidx(records: list[list[bytes]], *, min_fields: int = 2) -> bytes:
    """Rebuild a SaGa 3 NIDX table (each field 2-byte aligned, each record 4-byte aligned)."""
    cnt = len(records)
    hdr_sz = 8 + cnt * 4
    offs: list[int] = []
    body = bytearray()
    for fields in records:
        offs.append(hdr_sz + len(body))
        padded_fields = list(fields)
        while len(padded_fields) < min_fields:
            padded_fields.append(b'')
        for f in padded_fields:
            body.extend(struct.pack('<H', len(f)))
            body.extend(f)
            if len(f) & 1:
                body.append(0)
        pad = (-len(body)) % 4
        if pad:
            body.extend(b'\x00' * pad)
    out = bytearray(b'NIDX')
    out.extend(struct.pack('<I', cnt))
    out.extend(struct.pack(f'<{cnt}I', *offs))
    out.extend(body)
    return bytes(out)


def parse_msb(data: bytes) -> tuple[list[bytes], bytes]:
    """Parse a SaGa 3 MSB table (`u32 count`, then `count` `(u32 rel_off, u32 size)` pairs relative to byte 4)."""
    cnt = struct.unpack_from('<I', data, 0)[0]
    entries: list[bytes] = []
    max_end = 4 + cnt * 8
    for i in range(cnt):
        rel_off, sz = struct.unpack_from('<II', data, 4 + i * 8)
        abs_off = 4 + rel_off
        entries.append(data[abs_off : abs_off + sz])
        if abs_off + sz > max_end:
            max_end = abs_off + sz
    return entries, data[max_end:]


def build_msb(entries: list[bytes], trailer: bytes = b'') -> bytes:
    """Rebuild a SaGa 3 MSB string table (packed immediately after table, offsets relative to byte 4)."""
    cnt = len(entries)
    cur_rel = cnt * 8
    header = bytearray(struct.pack('<I', cnt))
    body = bytearray()
    for e in entries:
        header.extend(struct.pack('<II', cur_rel, len(e)))
        body.extend(e)
        cur_rel += len(e)
    return bytes(header + body + trailer)
