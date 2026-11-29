"""Minimal NitroFS and NDS ROM header/CRC helpers."""

from __future__ import annotations

import struct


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
