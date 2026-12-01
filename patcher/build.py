"""Build a patched SaGa 3 (NDS, EN v2.0.830 Beta) ROM with configurable QoL & Native 60 FPS patches.

Usage:
    python -m patcher.build                                  # uses patch_config.json
    python -m patcher.build --config my_config.json          # custom JSON config
    python -m patcher.build --input-rom <in.nds> --output-rom <out.nds> [--xdelta-out <patch.xdelta>] [--disasm]
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from .config import DEFAULT_CONFIG_FILENAME, PatchConfig, PatchOptions, load_config
from .minimap_fix import MINIMAP_MARK_FILE, big_dot_size_for, patch_minimap_enemy_dots
from .nitrofs import crc16_nds, parse_nftr, parse_nitrofs, parse_overlay_table
from .qol_asm import (
    ARM9_FOOTER_SIZE,
    ARM9_MODULE_PARAMS_VA,
    ARM9_ORIG_SIZE,
    ARM9_RAM_BASE,
    ITCM_PATCH_BASE,
    ITCM_PATCH_BSS_SIZE,
    ITCM_PATCH_SIZE,
    assemble_itcm_payload,
    draw_distance_fixed_point,
    encode_thumb_bl,
    field_b_speed_fixed_point,
    format_disassembly,
    select_arm9_hooks,
    select_arm9_patches,
    select_ov9_hooks,
    select_ov9_patches,
)
from .translation_fixes import apply_translation_fixes

REPO_ROOT = Path(__file__).resolve().parent.parent

BANNER_V1_SIZE = 0x840
BANNER_TITLE_SLOT_COUNT = 6  # JP, EN, FR, DE, IT, ES
BANNER_TITLE_SLOT_SIZE = 0x100
BANNER_TITLES_OFFSET = 0x240
BANNER_ENGLISH_TITLE = 'SaGa 3: Shadow or Light\nChampions of Time and Space\nSQUARE ENIX'


def encode_banner_title_slot(title: str) -> bytes:
    """Encode a DS/DSi home-menu banner title into a 256-byte NUL-padded UTF-16LE slot."""
    raw = title.encode('utf-16le')
    if len(raw) > BANNER_TITLE_SLOT_SIZE - 2:
        raise ValueError(f'Banner title too long ({len(raw)} bytes > {BANNER_TITLE_SLOT_SIZE - 2})')
    return raw + b'\x00' * (BANNER_TITLE_SLOT_SIZE - len(raw))


def _patch_banner(rom: bytearray, options: PatchOptions) -> None:
    """Replace all 6 v0x0001 NDS banner language titles with English and update Banner CRC16."""
    if not options.english_banner_title:
        return
    banner_off = struct.unpack_from('<I', rom, 0x68)[0]
    if banner_off == 0 or banner_off + BANNER_V1_SIZE > len(rom):
        raise ValueError(f'Invalid NDS banner offset {banner_off:#x}')
    ver = struct.unpack_from('<H', rom, banner_off)[0]
    if ver != 0x0001:
        raise ValueError(f'Unexpected NDS banner version {ver:#06x} (expected 0x0001)')

    slot = encode_banner_title_slot(BANNER_ENGLISH_TITLE)
    for i in range(BANNER_TITLE_SLOT_COUNT):
        pos = banner_off + BANNER_TITLES_OFFSET + i * BANNER_TITLE_SLOT_SIZE
        rom[pos : pos + BANNER_TITLE_SLOT_SIZE] = slot

    banner_crc = crc16_nds(bytes(rom[banner_off + 0x20 : banner_off + BANNER_V1_SIZE]))
    struct.pack_into('<H', rom, banner_off + 0x02, banner_crc)


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def _format_options_summary(options: PatchOptions) -> str:
    mul, shift = field_b_speed_fixed_point(options.field_b_speed_percent)
    ratio = 2.0 if shift == 0 else mul / (1 << shift)
    if options.enemy_draw_distance_enabled:
        dd_mul, dd_sh = draw_distance_fixed_point(options.enemy_draw_distance_multiplier)
        dd_line = (
            f'  enemy_draw_distance    : ON ({options.enemy_draw_distance_multiplier:g}x -> '
            f'{dd_mul / (1 << dd_sh):.3f}x, vanilla respawn)'
        )
    else:
        dd_line = '  enemy_draw_distance    : OFF (1.0x vanilla)'

    lines = [
        f'  battle_r_60fps         : {"ON" if options.battle_r_60fps else "OFF"}',
        (
            f'  field_b_speed          : ON (+{options.field_b_speed_percent}% -> {ratio:.3f}x)'
            if options.field_b_speed
            else '  field_b_speed          : OFF'
        ),
        f'  fast_loading_60fps     : {"ON" if options.fast_loading_60fps else "OFF"}',
        f'  fast_menus_and_fades   : {"ON" if options.fast_menus_and_fades else "OFF"}',
        dd_line,
        f'  english_banner_title   : {"ON" if options.english_banner_title else "OFF"}',
        (
            f'  minimap_enemy_dot_rad  : {options.minimap_enemy_dot_radius:g} px '
            f'(diameter {options.minimap_enemy_dot_diameter} px normal / '
            f'{big_dot_size_for(options.minimap_enemy_dot_radius)} px big)'
            if options.minimap_enemy_dot_enabled
            else '  minimap_enemy_dot_rad  : 4 px (diameter 8 px normal / 12 px big, vanilla/off)'
        ),
        f'  translation_fixes      : {"ON" if options.translation_fixes else "OFF"}',
    ]
    return '\n'.join(lines)


def _patch_arm9(
    rom: bytearray,
    options: PatchOptions,
    *,
    show_disasm: bool = False,
    verbose: bool = True,
) -> tuple[bytes | None, dict[str, int]]:
    """Patch ARM9 in-place, optionally append ITCM Entry 2 & relocate OVT9, and update header."""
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
    al_list_start, al_list_end, _al_data_start, _bss_s, _bss_e, comp_end = struct.unpack_from(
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

    # Assemble ITCM Entry 2 payload only when at least one hook feature is enabled
    itcm_payload: bytes | None = None
    labels: dict[str, int] = {}
    if options.needs_itcm:
        itcm_payload, labels = assemble_itcm_payload(ITCM_PATCH_BASE, options=options)
        if show_disasm and verbose:
            print('\n--- Disassembly of assembled ITCM payload ---')
            print(format_disassembly(itcm_payload, labels, ITCM_PATCH_BASE))
            print()

    # 1. Apply enabled surgical ARM9 patches
    for name, (va, expected, replacement) in select_arm9_patches(options).items():
        off = va - ARM9_RAM_BASE
        actual = bytes(arm9[off : off + len(expected)])
        if actual != expected:
            raise ValueError(
                f'ARM9 patch {name} mismatch @ {va:#x}: got {actual.hex()}, expected {expected.hex()}'
            )
        arm9[off : off + len(replacement)] = replacement

    # 2. Apply enabled ARM9 BL hook sites
    for name, (va, expected, target_label) in select_arm9_hooks(options).items():
        off = va - ARM9_RAM_BASE
        actual = bytes(arm9[off : off + len(expected)])
        if actual != expected:
            raise ValueError(
                f'ARM9 hook {name} mismatch @ {va:#x}: got {actual.hex()}, expected {expected.hex()}'
            )
        arm9[off : off + 4] = encode_thumb_bl(va, labels[target_label])

    if not options.needs_itcm:
        rom[arm9_off : arm9_off + arm9_sz] = arm9
        return None, {}

    assert itcm_payload is not None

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


def _patch_overlays(rom: bytearray, labels: dict[str, int], options: PatchOptions) -> None:
    """Apply enabled in-place surgical patches and BL hooks to uncompressed ARM9 overlays."""
    ov_patches = select_ov9_patches(options)
    ov_hooks = select_ov9_hooks(options)
    if not ov_patches and not ov_hooks:
        return

    ov_by_id = {ov['ov_id']: ov for ov in parse_overlay_table(rom)}

    # 1. Surgical overlay patches
    for name, (ov_id, va, expected, replacement) in ov_patches.items():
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
    for name, (ov_id, va, expected, target_label) in ov_hooks.items():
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
        rom[rom_pos : rom_pos + 4] = encode_thumb_bl(va, labels[target_label])


def _append_nitrofs_files(
    rom: bytearray,
    files: dict[str, tuple[int, int, int]],
    fat_off: int,
    patched_files: dict[str, bytes],
    *,
    verbose: bool = True,
) -> None:
    """Append modified NitroFS files at 512-byte alignment and update FAT + used_rom_size."""
    if not patched_files:
        return
    cart_cap = 1 << (17 + rom[0x14])
    used_sz = struct.unpack_from('<I', rom, 0x80)[0]
    if len(rom) < used_sz:
        rom.extend(b'\xFF' * (used_sz - len(rom)))

    for fname, fdata in patched_files.items():
        pad_target = _align(len(rom), 0x200)
        if pad_target > len(rom):
            rom.extend(b'\xFF' * (pad_target - len(rom)))
        fid = files[fname][0]
        fstart = len(rom)
        rom.extend(fdata)
        fend = len(rom)
        if fend > cart_cap:
            raise ValueError(f'Appended file {fname} ({fend:#x}) exceeds cart capacity {cart_cap:#x}')
        struct.pack_into('<II', rom, fat_off + fid * 8, fstart, fend)
        if verbose:
            print(f'  FAT[{fid:4d}] {fname} -> {fstart:#x}..{fend:#x} ({len(fdata)} bytes)')

    struct.pack_into('<I', rom, 0x80, len(rom))


def patch_rom_bytes(
    src_rom: bytes,
    *,
    options: PatchOptions | None = None,
    show_disasm: bool = False,
    verbose: bool = True,
) -> tuple[bytes, bytes | None, dict[str, int]]:
    """Apply all enabled patch options to clean SaGa 3 EN v2.0.830 Beta ROM bytes."""
    if options is None:
        options = PatchOptions()

    rom = bytearray(src_rom)
    if rom[0x0C:0x10] != b'BZ3J':
        raise ValueError(f'Unexpected Game ID {rom[0x0C:0x10]!r} (expected b"BZ3J")')

    files, fat_off, _ = parse_nitrofs(rom)

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return bytes(rom[off : off + sz])

    patched_files: dict[str, bytes] = {}
    if options.minimap_enemy_dot_enabled:
        patched_files[MINIMAP_MARK_FILE] = patch_minimap_enemy_dots(
            read_nfs(MINIMAP_MARK_FILE),
            options.minimap_enemy_dot_radius,
        )
        if verbose:
            print(
                f'  Minimap enemy dot: patched {MINIMAP_MARK_FILE} '
                f'Cells 13/15 (radius {options.minimap_enemy_dot_radius:g} px, '
                f'diameter {options.minimap_enemy_dot_diameter} px) & '
                f'Cell 14 (diameter {big_dot_size_for(options.minimap_enemy_dot_radius)} px).'
            )

    if options.translation_fixes:
        iwa_font = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
        sys_font = parse_nftr(read_nfs('data/font/system.NFTR'))
        tx_files, tx_stats = apply_translation_fixes(src_rom, files, iwa_font, sys_font)
        overlap = set(patched_files) & set(tx_files)
        assert not overlap, f'Unexpected NitroFS overlap: {overlap}'
        patched_files.update(tx_files)
        if verbose and tx_files:
            print(
                f'  Translation fixes: patched {len(tx_files)} NitroFS files '
                f'(DCPB={tx_stats.get("dcpb_files", 0)}, NIDX={tx_stats.get("nidx_files", 0)}, '
                f'MSB={tx_stats.get("msb_files", 0)}).'
            )

    itcm_payload, labels = _patch_arm9(rom, options, show_disasm=show_disasm, verbose=verbose)
    _patch_overlays(rom, labels, options)
    _patch_banner(rom, options)
    _append_nitrofs_files(rom, files, fat_off, patched_files, verbose=verbose)

    # Recalculate NDS header CRC-16 (bytes 0x000..0x15D stored at 0x15E)
    new_crc = crc16_nds(bytes(rom[:0x15E]))
    struct.pack_into('<H', rom, 0x15E, new_crc)
    return bytes(rom), itcm_payload, labels


def build_rom(
    input_rom: Path,
    output_rom: Path,
    xdelta_out: Path | None = None,
    *,
    options: PatchOptions | None = None,
    show_disasm: bool = False,
    verbose: bool = True,
) -> None:
    """Build the patched SaGa 3 ROM and optionally generate an xdelta3 patch."""
    if options is None:
        options = PatchOptions()

    if verbose:
        print(f'Reading source ROM: {input_rom}')
        print('Active patch options:')
        print(_format_options_summary(options))
        print()

    patched, itcm_payload, labels = patch_rom_bytes(
        input_rom.read_bytes(),
        options=options,
        show_disasm=show_disasm,
        verbose=verbose,
    )

    output_rom.parent.mkdir(parents=True, exist_ok=True)
    output_rom.write_bytes(patched)

    if verbose:
        new_crc = struct.unpack_from('<H', patched, 0x15E)[0]
        sha = hashlib.sha256(patched).hexdigest()
        print(f'Built patched ROM: {output_rom}')
        print(f'  Size:         {len(patched):,} bytes ({len(patched):#x})')
        print(f'  Header CRC16: {new_crc:#06x}')
        if itcm_payload is not None:
            used_bytes = len(itcm_payload.rstrip(b'\x00'))
            print(f'  ITCM Entry 2: {ITCM_PATCH_BASE:#010x} ({used_bytes}/{ITCM_PATCH_SIZE} bytes used)')
            print(f'  Hooks:        { {k: hex(v) for k, v in labels.items() if k in ("fast_60fps_hook", "sym_dist_spawn", "sym_dist_cull", "scale_field_speed", "field_sym_spd_a", "field_sym_spd_c")} }')
        else:
            print('  ITCM Entry 2: disabled (no ASM hook features enabled)')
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
        if verbose:
            print(f'Generated xdelta3 patch: {xdelta_out} ({xdelta_out.stat().st_size:,} bytes)')


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Build SaGa 3 (NDS, EN v2.0.830 Beta) configurable QoL + Native 60 FPS ROM.'
    )
    parser.add_argument(
        '--config',
        '-c',
        type=Path,
        default=None,
        help=f'Path to JSON config file (default: {DEFAULT_CONFIG_FILENAME} in repo root if present)',
    )
    parser.add_argument(
        '--input-rom',
        type=Path,
        default=None,
        help='Path to clean SaGa 3 EN v2.0.830 Beta ROM (overrides paths.input_rom in config)',
    )
    parser.add_argument(
        '--output-rom',
        '-o',
        type=Path,
        default=None,
        help='Path to write the patched ROM (overrides paths.output_rom in config)',
    )
    parser.add_argument(
        '--xdelta-out',
        '--xdelta',
        type=Path,
        default=None,
        help='Optional path to write an xdelta3 patch (overrides paths.xdelta in config)',
    )
    parser.add_argument(
        '--no-xdelta',
        action='store_true',
        help='Skip generating an .xdelta file even if paths.xdelta is set in config',
    )
    parser.add_argument('--disasm', action='store_true', help='Print Capstone disassembly of ITCM payload')
    args = parser.parse_args()

    cfg_path = args.config
    if cfg_path is None:
        default_cfg = REPO_ROOT / DEFAULT_CONFIG_FILENAME
        if default_cfg.is_file():
            cfg_path = default_cfg

    if cfg_path is not None:
        cfg = load_config(cfg_path)
        print(f'Loaded config: {cfg.source_path}')
    else:
        cfg = PatchConfig()

    input_rom = args.input_rom or cfg.paths.input_rom
    output_rom = args.output_rom or cfg.paths.output_rom
    xdelta_out = None if args.no_xdelta else (args.xdelta_out or cfg.paths.xdelta)

    if input_rom is None:
        parser.error('No input ROM provided. Pass --input-rom or set paths.input_rom in patch_config.json.')
    if output_rom is None:
        parser.error('No output ROM provided. Pass --output-rom or set paths.output_rom in patch_config.json.')

    build_rom(
        input_rom,
        output_rom,
        xdelta_out,
        options=cfg.options,
        show_disasm=args.disasm,
        verbose=True,
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())
