"""Build a patched SaGa 3 (NDS, EN v2.0.830 Beta) ROM with Native 60 FPS & QoL patches."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import subprocess
from pathlib import Path

from .nitrofs import crc16_nds, parse_overlay_table
from .qol_asm import (
    ARM9_FOOTER_SIZE,
    ARM9_MODULE_PARAMS_VA,
    ARM9_ORIG_SIZE,
    ARM9_RAM_BASE,
    FAST_MENU_PATCHES,
    HOOK_SITES,
    ITCM_PATCH_BASE,
    ITCM_PATCH_BSS_SIZE,
    ITCM_PATCH_SIZE,
    OV9_HOOK_SITES,
    OVERLAY_PATCHES,
    assemble_itcm_payload,
    encode_thumb_bl,
)


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def _patch_arm9(rom: bytearray) -> tuple[bytes, dict[str, int]]:
    """Patch ARM9 in-place, append ITCM Entry 2, relocate OVT9, and update header."""
    arm9_off, _arm9_entry, arm9_ram, arm9_sz = struct.unpack_from('<4I', rom, 0x20)
    arm7_off = struct.unpack_from('<I', rom, 0x30)[0]
    ovt9_off, ovt9_sz = struct.unpack_from('<2I', rom, 0x50)
    used_rom_sz = struct.unpack_from('<I', rom, 0x80)[0]
    cart_cap = 1 << (17 + rom[0x14])

    if arm9_ram != ARM9_RAM_BASE or arm9_sz != ARM9_ORIG_SIZE:
        raise ValueError(
            f'Unexpected ARM9 layout: ram={arm9_ram:#x}, size={arm9_sz:#x} '
            f'(expected ram={ARM9_RAM_BASE:#x}, size={ARM9_ORIG_SIZE:#x}). '
            f'Make sure the input ROM is SaGa 3 EN v2.0.830 Beta (unmodified).'
        )

    footer_off = arm9_off + arm9_sz
    footer = bytes(rom[footer_off : footer_off + ARM9_FOOTER_SIZE])
    if footer[:4] != b'\x21\x06\xc0\xde' or footer[12:16] != b'\x21\x06\xc0\xde':
        raise ValueError(f'Unexpected ARM9 nitrocode footer: {footer.hex()}')

    if ovt9_off != footer_off + ARM9_FOOTER_SIZE:
        raise ValueError(
            f'Unexpected OVT9 offset {ovt9_off:#x} (expected {footer_off + ARM9_FOOTER_SIZE:#x})'
        )
    ovt9_bytes = bytes(rom[ovt9_off : ovt9_off + ovt9_sz])

    arm9 = bytearray(rom[arm9_off : arm9_off + arm9_sz])

    # Validate NitroSDK moduleParams (uncompressed, 2 autoload entries)
    mp_off = ARM9_MODULE_PARAMS_VA - ARM9_RAM_BASE
    al_list_start, al_list_end, al_data_start, _bss_s, _bss_e, comp_end = struct.unpack_from(
        '<6I', arm9, mp_off
    )
    if comp_end != 0:
        raise ValueError(f'Expected uncompressed ARM9 (comp_end=0), got {comp_end:#x}')
    if al_list_end - al_list_start != 24:
        raise ValueError(f'Expected 2 vanilla autoload entries (24 B), got {al_list_end - al_list_start}')
    if al_list_end != ARM9_RAM_BASE + arm9_sz:
        raise ValueError(
            f'Autoload list end {al_list_end:#x} != ARM9 end {ARM9_RAM_BASE + arm9_sz:#x}'
        )

    # Assemble ITCM Entry 2 payload
    itcm_payload, labels = assemble_itcm_payload(ITCM_PATCH_BASE)

    # 1. Apply surgical ARM9 patches
    for name, (va, expected, replacement) in FAST_MENU_PATCHES.items():
        off = va - ARM9_RAM_BASE
        actual = bytes(arm9[off : off + len(expected)])
        if actual != expected:
            raise ValueError(
                f'ARM9 patch {name} mismatch @ {va:#x}: got {actual.hex()}, expected {expected.hex()}'
            )
        arm9[off : off + len(replacement)] = replacement

    # 2. Apply ARM9 BL hook sites
    for name, (va, expected, target_label) in HOOK_SITES.items():
        off = va - ARM9_RAM_BASE
        actual = bytes(arm9[off : off + len(expected)])
        if actual != expected:
            raise ValueError(
                f'ARM9 hook {name} mismatch @ {va:#x}: got {actual.hex()}, expected {expected.hex()}'
            )
        bl_bytes = encode_thumb_bl(va, labels[target_label])
        arm9[off : off + 4] = bl_bytes

    # 3. Rebuild ARM9 tail: [code + existing al_data] + [ITCM Entry 2] + [3-entry al_list]
    al_list_off = al_list_start - ARM9_RAM_BASE
    old_al_list = bytes(arm9[al_list_off : al_list_off + 24])
    entry2_desc = struct.pack('<3I', ITCM_PATCH_BASE, ITCM_PATCH_SIZE, ITCM_PATCH_BSS_SIZE)
    new_al_list = old_al_list + entry2_desc

    new_arm9 = bytearray(arm9[:al_list_off])
    new_arm9 += itcm_payload
    new_al_list_start = ARM9_RAM_BASE + len(new_arm9)
    new_arm9 += new_al_list
    new_al_list_end = ARM9_RAM_BASE + len(new_arm9)

    struct.pack_into('<2I', new_arm9, mp_off, new_al_list_start, new_al_list_end)

    # Verify new ARM9 + 24-byte footer fit cleanly before ARM7
    new_arm9_end = arm9_off + len(new_arm9)
    new_footer_end = new_arm9_end + ARM9_FOOTER_SIZE
    if new_footer_end > arm7_off:
        raise ValueError(
            f'New ARM9 + footer end ({new_footer_end:#x}) overflows ARM7 ({arm7_off:#x})!'
        )

    # Write expanded ARM9 + 24-byte nitrocode footer + zero pad up to ARM7
    rom[arm9_off:new_arm9_end] = new_arm9
    rom[new_arm9_end:new_footer_end] = footer
    rom[new_footer_end:arm7_off] = b'\x00' * (arm7_off - new_footer_end)

    # Relocate OVT9 (192 bytes) to 512-byte-aligned end of ROM (keeps ARM7/FNT/FAT/NitroFS untouched!)
    new_ovt9_off = _align(max(len(rom), used_rom_sz), 0x200)
    new_used_sz = _align(new_ovt9_off + ovt9_sz, 0x200)
    if new_used_sz > cart_cap:
        raise ValueError(f'New ROM size {new_used_sz:#x} exceeds cart capacity {cart_cap:#x}')

    if len(rom) < new_used_sz:
        rom.extend(b'\x00' * (new_used_sz - len(rom)))
    rom[new_ovt9_off : new_ovt9_off + ovt9_sz] = ovt9_bytes

    # Update NDS header fields: arm9_size (0x2C), arm9_ovt_off (0x50), used_rom_size (0x80)
    struct.pack_into('<I', rom, 0x2C, len(new_arm9))
    struct.pack_into('<I', rom, 0x50, new_ovt9_off)
    struct.pack_into('<I', rom, 0x80, new_used_sz)

    return itcm_payload, labels


def _patch_overlays(rom: bytearray, labels: dict[str, int]) -> None:
    """Apply in-place surgical patches and BL hooks to uncompressed ARM9 overlays."""
    ov_by_id = {ov['ov_id']: ov for ov in parse_overlay_table(rom)}

    # 1. Surgical overlay patches
    for name, (ov_id, va, expected, replacement) in OVERLAY_PATCHES.items():
        ov = ov_by_id[ov_id]
        if ov['flags'] != 0:
            raise ValueError(f'OV9_{ov_id} is compressed (flags={ov["flags"]:#x}); cannot patch in-place')
        rom_pos = ov['rom_start'] + (va - ov['ram_addr'])
        actual = bytes(rom[rom_pos : rom_pos + len(expected)])
        if actual != expected:
            raise ValueError(
                f'OV9_{ov_id} patch {name} mismatch @ {va:#x}: '
                f'got {actual.hex()}, expected {expected.hex()}'
            )
        rom[rom_pos : rom_pos + len(replacement)] = replacement

    # 2. Overlay BL hook sites into ITCM Entry 2
    for name, (ov_id, va, expected, target_label) in OV9_HOOK_SITES.items():
        ov = ov_by_id[ov_id]
        if ov['flags'] != 0:
            raise ValueError(f'OV9_{ov_id} is compressed (flags={ov["flags"]:#x}); cannot hook in-place')
        rom_pos = ov['rom_start'] + (va - ov['ram_addr'])
        actual = bytes(rom[rom_pos : rom_pos + len(expected)])
        if actual != expected:
            raise ValueError(
                f'OV9_{ov_id} hook {name} mismatch @ {va:#x}: '
                f'got {actual.hex()}, expected {expected.hex()}'
            )
        bl_bytes = encode_thumb_bl(va, labels[target_label])
        rom[rom_pos : rom_pos + 4] = bl_bytes


def build_rom(input_rom: Path, output_rom: Path, xdelta_out: Path | None = None) -> None:
    """Build the patched SaGa 3 ROM and optionally generate an xdelta3 patch."""
    rom = bytearray(input_rom.read_bytes())
    if rom[0x0C:0x10] != b'BZ3J':
        raise ValueError(f'Unexpected Game ID {rom[0x0C:0x10]!r} (expected b"BZ3J")')

    itcm_payload, labels = _patch_arm9(rom)
    _patch_overlays(rom, labels)

    # Recalculate NDS header CRC-16 (bytes 0x000..0x15D stored at 0x15E)
    new_crc = crc16_nds(bytes(rom[:0x15E]))
    struct.pack_into('<H', rom, 0x15E, new_crc)

    output_rom.parent.mkdir(parents=True, exist_ok=True)
    output_rom.write_bytes(rom)

    sha = hashlib.sha256(rom).hexdigest()
    used_bytes = len(itcm_payload.rstrip(b'\x00'))
    print(f'Built patched ROM: {output_rom}')
    print(f'  Size:         {len(rom):,} bytes ({len(rom):#x})')
    print(f'  Header CRC16: {new_crc:#06x}')
    print(f'  ITCM Entry 2: {ITCM_PATCH_BASE:#010x} ({used_bytes}/{ITCM_PATCH_SIZE} bytes used)')
    print(f'  Hooks:        { {k: hex(v) for k, v in labels.items() if not k.startswith("sym_r")} }')
    print(f'  SHA-256:      {sha}')

    if xdelta_out is not None:
        xdelta_exe = shutil.which('xdelta3')
        if not xdelta_exe:
            raise FileNotFoundError('xdelta3 not found on PATH; cannot generate .xdelta patch')
        xdelta_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [xdelta_exe, '-e', '-f', '-s', str(input_rom), str(output_rom), str(xdelta_out)],
            check=True,
        )
        print(f'Generated xdelta3 patch: {xdelta_out} ({xdelta_out.stat().st_size:,} bytes)')


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Build SaGa 3 (NDS, EN v2.0.830 Beta) QoL + Native 60 FPS ROM.'
    )
    parser.add_argument('--input-rom', required=True, type=Path, help='Path to clean SaGa 3 EN v2.0.830 Beta ROM')
    parser.add_argument('--output-rom', required=True, type=Path, help='Path to write the patched ROM')
    parser.add_argument('--xdelta-out', type=Path, default=None, help='Optional path to write an xdelta3 patch')
    args = parser.parse_args()
    build_rom(args.input_rom, args.output_rom, args.xdelta_out)


if __name__ == '__main__':
    main()
