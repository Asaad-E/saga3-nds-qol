"""Independent binary integrity verifier for the SaGa 3 (NDS) configurable QoL + Native 60 FPS ROM."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from patcher.build import (
    BANNER_ENGLISH_TITLE,
    BANNER_TITLE_SLOT_COUNT,
    BANNER_TITLE_SLOT_SIZE,
    BANNER_TITLES_OFFSET,
    BANNER_V1_SIZE,
    encode_banner_title_slot,
)
from patcher.config import DEFAULT_CONFIG_FILENAME, PatchConfig, PatchOptions, load_config
from patcher.minimap_fix import (
    CELL_13_OFFSET,
    CELL_14_OFFSET,
    CELL_15_OFFSET,
    CELL_BYTES_16X16_4BPP,
    MINIMAP_MARK_FILE,
    big_dot_size_for,
    build_enemy_dot_cells,
)
from patcher.nitrofs import crc16_nds, parse_nftr, parse_nitrofs, parse_overlay_table
from patcher.qol_asm import (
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
    draw_distance_fixed_point,
    encode_thumb_bl,
    field_b_speed_fixed_point,
    select_arm9_hooks,
    select_arm9_patches,
    select_ov9_hooks,
    select_ov9_patches,
)
from patcher.translation_fixes import expected_translation_files, verify_translation_fixes


def decode_thumb_bl(src_pc: int, raw4: bytes) -> int:
    hw1, hw2 = struct.unpack('<HH', raw4)
    assert (hw1 & 0xF800) == 0xF000 and (hw2 & 0xF800) == 0xF800, f'Not a BL @ {src_pc:#x}: {raw4.hex()}'
    s = (hw1 & 0x7FF) << 12
    if s & (1 << 22):
        s -= 1 << 23
    return src_pc + 4 + s + ((hw2 & 0x7FF) << 1)


def verify(
    clean_rom_path: Path,
    patched_rom_path: Path,
    xdelta_path: Path | None,
    options: PatchOptions | None = None,
) -> None:
    if options is None:
        options = PatchOptions()

    clean = clean_rom_path.read_bytes()
    patched = patched_rom_path.read_bytes()

    # 1. Header CRC16, Game ID, size & capacity
    assert patched[0x0C:0x10] == b'BZ3J', f'Bad Game ID: {patched[0x0C:0x10]!r}'
    stored_crc = struct.unpack_from('<H', patched, 0x15E)[0]
    calc_crc = crc16_nds(patched[:0x15E])
    assert stored_crc == calc_crc, f'Header CRC16 mismatch: stored={stored_crc:#x}, calc={calc_crc:#x}'

    used_sz = struct.unpack_from('<I', patched, 0x80)[0]
    cart_cap = 1 << (17 + patched[0x14])
    assert used_sz == len(patched), f'used_rom_size {used_sz:#x} != file len {len(patched):#x}'
    assert used_sz <= cart_cap, f'used_rom_size {used_sz:#x} > cart capacity {cart_cap:#x}'
    print(f'[OK] Header CRC16={calc_crc:#06x}, size={len(patched):,} B <= cap={cart_cap:,} B')

    # 2. ARM9 layout, 24-byte nitrocode footer, zero gap before ARM7, relocated OVT9
    arm9_off, _arm9_entry, arm9_ram, arm9_sz = struct.unpack_from('<4I', patched, 0x20)
    arm7_off, _a7_e, _a7_r, arm7_sz = struct.unpack_from('<4I', patched, 0x30)
    fnt_off, fnt_sz, fat_off, fat_sz = struct.unpack_from('<4I', patched, 0x40)
    ovt9_off, ovt9_sz = struct.unpack_from('<2I', patched, 0x50)
    clean_ovt9_off, clean_ovt9_sz = struct.unpack_from('<2I', clean, 0x50)

    if options.needs_itcm:
        expected_arm9_sz = ARM9_ORIG_SIZE + ITCM_PATCH_SIZE + 12
        assert arm9_ram == ARM9_RAM_BASE and arm9_sz == expected_arm9_sz, (
            f'ARM9 size {arm9_sz:#x} != expected {expected_arm9_sz:#x}'
        )
        new_footer_off = arm9_off + arm9_sz
        old_footer_off = arm9_off + ARM9_ORIG_SIZE
        assert patched[new_footer_off : new_footer_off + ARM9_FOOTER_SIZE] == clean[
            old_footer_off : old_footer_off + ARM9_FOOTER_SIZE
        ], 'ARM9 24-byte nitrocode footer mismatch!'
        gap = patched[new_footer_off + ARM9_FOOTER_SIZE : arm7_off]
        expected_gap = arm7_off - (new_footer_off + ARM9_FOOTER_SIZE)
        assert len(gap) == expected_gap and expected_gap >= 0 and all(b == 0 for b in gap), (
            f'Unexpected gap before ARM7: len={len(gap):#x}'
        )
        assert ovt9_sz == clean_ovt9_sz
        assert patched[ovt9_off : ovt9_off + ovt9_sz] == clean[clean_ovt9_off : clean_ovt9_off + clean_ovt9_sz], (
            'Relocated OVT9 bytes differ from clean OVT9!'
        )
        print(
            f'[OK] ARM9={arm9_sz:#x}, 24B footer intact, {len(gap)}B clean gap before ARM7, '
            f'OVT9 relocated cleanly to {ovt9_off:#x}'
        )
    else:
        assert arm9_ram == ARM9_RAM_BASE and arm9_sz == ARM9_ORIG_SIZE, (
            f'Expected vanilla ARM9 size {ARM9_ORIG_SIZE:#x}, got {arm9_sz:#x}'
        )
        assert ovt9_off == clean_ovt9_off and ovt9_sz == clean_ovt9_sz
        print('[OK] ARM9 size and OVT9 offset kept vanilla (ITCM Entry 2 disabled)')

    # 3. Verify ARM7, FNT are 100% byte-identical and FAT diff matches enabled NitroFS patches
    assert patched[arm7_off : arm7_off + arm7_sz] == clean[arm7_off : arm7_off + arm7_sz], 'ARM7 modified!'
    assert patched[fnt_off : fnt_off + fnt_sz] == clean[fnt_off : fnt_off + fnt_sz], 'FNT modified!'

    files, _, _ = parse_nitrofs(patched)
    clean_files, _, _ = parse_nitrofs(clean)
    fid_to_name = {fid: name for name, (fid, _, _) in files.items()}
    changed_fids = [
        fid
        for fid in range(fat_sz // 8)
        if struct.unpack_from('<II', clean, fat_off + fid * 8)
        != struct.unpack_from('<II', patched, fat_off + fid * 8)
    ]
    changed_names = {fid_to_name[fid] for fid in changed_fids}
    expected_nfs: set[str] = set()
    if options.minimap_enemy_dot_enabled:
        expected_nfs.add(MINIMAP_MARK_FILE)
    if options.translation_fixes:
        expected_nfs |= expected_translation_files(clean, clean_files)
    assert changed_names == expected_nfs, (
        f'FAT diff mismatch: unexpected={sorted(changed_names - expected_nfs)}, '
        f'missing={sorted(expected_nfs - changed_names)}'
    )
    print(f'[OK] ARM7 & FNT byte-identical; FAT diff verified ({len(changed_fids)} patched NitroFS file(s))')

    # 4. Autoload table & ITCM Entry 2 payload
    arm9 = patched[arm9_off : arm9_off + arm9_sz]
    mp_off = ARM9_MODULE_PARAMS_VA - ARM9_RAM_BASE
    al_s, al_e, _al_d, _bss_s, _bss_e, comp_e = struct.unpack_from('<6I', arm9, mp_off)
    assert comp_e == 0, 'ARM9 comp_end must be 0'
    assert al_e == ARM9_RAM_BASE + arm9_sz

    labels: dict[str, int] = {}
    actual_payload: bytes | None = None
    if options.needs_itcm:
        assert al_e - al_s == 36, f'Expected 3 autoload entries (36 B), got {al_e - al_s}'
        entries = [struct.unpack_from('<3I', arm9, (al_s - ARM9_RAM_BASE) + i * 12) for i in range(3)]
        assert entries[2] == (ITCM_PATCH_BASE, ITCM_PATCH_SIZE, ITCM_PATCH_BSS_SIZE), (
            f'Unexpected Entry 2: {entries[2]}'
        )
        expected_payload, labels = assemble_itcm_payload(ITCM_PATCH_BASE, options=options)
        actual_payload = arm9[(al_s - ARM9_RAM_BASE) - ITCM_PATCH_SIZE : (al_s - ARM9_RAM_BASE)]
        assert actual_payload == expected_payload, 'ITCM Entry 2 payload bytes mismatch!'
        used_bytes = len(actual_payload.rstrip(b'\x00'))
        print(
            f'[OK] 3-entry autoload table & ITCM Entry 2 @ {ITCM_PATCH_BASE:#010x} verified '
            f'({used_bytes}/{ITCM_PATCH_SIZE} B)'
        )
    else:
        assert al_e - al_s == 24, f'Expected 2 vanilla autoload entries (24 B), got {al_e - al_s}'
        print('[OK] 2-entry vanilla autoload table verified')

    # 5. Verify ALL ARM9 patches & hooks (enabled == patched, disabled == vanilla)
    active_arm9_patches = select_arm9_patches(options)
    active_arm9_hooks = select_arm9_hooks(options)
    n_arm9_on = 0
    n_arm9_off = 0
    for name, (va, orig, repl) in FAST_MENU_PATCHES.items():
        off = va - ARM9_RAM_BASE
        expected = repl if name in active_arm9_patches else orig
        got = arm9[off : off + len(expected)]
        assert got == expected, f'ARM9 patch {name} @ {va:#x}: got {got.hex()}, expected {expected.hex()}'
        if name in active_arm9_patches:
            n_arm9_on += 1
        else:
            n_arm9_off += 1

    for name, (va, orig, target_label) in HOOK_SITES.items():
        off = va - ARM9_RAM_BASE
        got = arm9[off : off + 4]
        if name in active_arm9_hooks:
            expected_bl = encode_thumb_bl(va, labels[target_label])
            assert got == expected_bl, f'ARM9 hook {name} @ {va:#x} mismatch'
            assert decode_thumb_bl(va, got) == labels[target_label]
        else:
            assert got == orig, f'Disabled ARM9 hook {name} @ {va:#x} was modified: {got.hex()}'

    print(
        f'[OK] ARM9 patches verified ({n_arm9_on} enabled, {n_arm9_off} kept vanilla; '
        f'{len(active_arm9_hooks)} ARM9 hook active)'
    )

    # 6. Verify ALL OV9 patches & hooks + ensure NO stray bytes after ARM7 were altered
    ov_by_id = {ov['ov_id']: ov for ov in parse_overlay_table(patched)}
    active_ov9_patches = select_ov9_patches(options)
    active_ov9_hooks = select_ov9_hooks(options)
    allowed_ov_diffs: set[int] = set()
    n_ov_on = 0
    n_ov_off = 0

    for name, (ov_id, va, orig, repl) in OVERLAY_PATCHES.items():
        ov = ov_by_id[ov_id]
        pos = ov['rom_start'] + (va - ov['ram_addr'])
        expected = repl if name in active_ov9_patches else orig
        got = patched[pos : pos + len(expected)]
        assert got == expected, f'OV9_{ov_id} patch {name} @ {va:#x}: got {got.hex()}, expected {expected.hex()}'
        if name in active_ov9_patches:
            allowed_ov_diffs.update(range(pos, pos + len(expected)))
            n_ov_on += 1
        else:
            n_ov_off += 1

    for name, (ov_id, va, orig, target_label) in OV9_HOOK_SITES.items():
        ov = ov_by_id[ov_id]
        pos = ov['rom_start'] + (va - ov['ram_addr'])
        got = patched[pos : pos + 4]
        if name in active_ov9_hooks:
            expected_bl = encode_thumb_bl(va, labels[target_label])
            assert got == expected_bl, f'OV9_{ov_id} hook {name} @ {va:#x} mismatch'
            assert decode_thumb_bl(va, got) == labels[target_label]
            allowed_ov_diffs.update(range(pos, pos + 4))
        else:
            assert got == orig, f'Disabled OV9_{ov_id} hook {name} @ {va:#x} was modified: {got.hex()}'

    # 6b. Verify NDS Banner title & Banner CRC16 (0x00166E00..0x00167640)
    banner_off = struct.unpack_from('<I', patched, 0x68)[0]
    assert banner_off == struct.unpack_from('<I', clean, 0x68)[0], 'Banner offset changed!'
    banner_ver, banner_crc = struct.unpack_from('<HH', patched, banner_off)
    assert banner_ver == 0x0001, f'Unexpected banner version {banner_ver:#06x}'
    calc_banner_crc = crc16_nds(patched[banner_off + 0x20 : banner_off + BANNER_V1_SIZE])
    assert banner_crc == calc_banner_crc, (
        f'Banner CRC16 mismatch: stored={banner_crc:#06x}, calc={calc_banner_crc:#06x}'
    )
    assert patched[banner_off + 0x20 : banner_off + BANNER_TITLES_OFFSET] == clean[
        banner_off + 0x20 : banner_off + BANNER_TITLES_OFFSET
    ], 'Banner icon/palette modified!'
    if options.english_banner_title:
        expected_slot = encode_banner_title_slot(BANNER_ENGLISH_TITLE)
        for i in range(BANNER_TITLE_SLOT_COUNT):
            slot_pos = banner_off + BANNER_TITLES_OFFSET + i * BANNER_TITLE_SLOT_SIZE
            got_slot = patched[slot_pos : slot_pos + BANNER_TITLE_SLOT_SIZE]
            assert got_slot == expected_slot, f'Banner title slot {i} mismatch!'
        allowed_ov_diffs.update(range(banner_off + 0x02, banner_off + 0x04))
        allowed_ov_diffs.update(
            range(
                banner_off + BANNER_TITLES_OFFSET,
                banner_off + BANNER_TITLES_OFFSET + BANNER_TITLE_SLOT_COUNT * BANNER_TITLE_SLOT_SIZE,
            )
        )
        print(
            f'[OK] NDS Banner English title verified across all {BANNER_TITLE_SLOT_COUNT} slots '
            f'(CRC16={banner_crc:#06x}, icon intact)'
        )
    else:
        assert patched[banner_off : banner_off + BANNER_V1_SIZE] == clean[
            banner_off : banner_off + BANNER_V1_SIZE
        ], 'Banner modified while english_banner_title is disabled!'
        print(f'[OK] NDS Banner kept 100% vanilla (CRC16={banner_crc:#06x})')

    # Allow FAT entry diffs for expected appended NitroFS files
    for fid in changed_fids:
        allowed_ov_diffs.update(range(fat_off + fid * 8, fat_off + fid * 8 + 8))

    stray_diffs = [
        i
        for i in range(arm7_off, len(clean))
        if patched[i] != clean[i] and i not in allowed_ov_diffs
    ]
    assert not stray_diffs, f'Found {len(stray_diffs)} unexpected stray diffs after ARM7 (first: {stray_diffs[:8]})'
    print(
        f'[OK] OV9 overlay patches verified ({n_ov_on} enabled, {n_ov_off} kept vanilla; '
        f'{len(active_ov9_hooks)} OV9 hooks active; 0 stray diffs across {len(clean) - arm7_off:,} post-ARM7 bytes!)'
    )

    if options.enemy_draw_distance_enabled:
        dd_mul, dd_sh = draw_distance_fixed_point(options.enemy_draw_distance_multiplier)
        print(
            f'[OK] Enemy draw distance verified: {options.enemy_draw_distance_multiplier:g}x '
            f'(effective {dd_mul / (1 << dd_sh):.3f}x, defeated respawn 100% vanilla).'
        )
    if options.field_b_speed:
        spd_mul, spd_sh = field_b_speed_fixed_point(options.field_b_speed_percent)
        ratio = 2.0 if spd_sh == 0 else spd_mul / (1 << spd_sh)
        print(
            f'[OK] Field Hold-B synced speed verified: +{options.field_b_speed_percent}% '
            f'(effective {ratio:.3f}x, collision sub-stepping & lava compensation enabled).'
        )

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return patched[off : off + sz]

    # 6c. Verify minimap enemy dots (data/menu/field/mark.NCGR Cells 13, 14, 15)
    mark_ncgr = read_nfs(MINIMAP_MARK_FILE)
    exp_normal, exp_big = build_enemy_dot_cells(options.minimap_enemy_dot_radius)
    for cell_id, off, expected_cell in (
        (13, CELL_13_OFFSET, exp_normal),
        (14, CELL_14_OFFSET, exp_big),
        (15, CELL_15_OFFSET, exp_normal),
    ):
        actual_cell = mark_ncgr[off : off + CELL_BYTES_16X16_4BPP]
        assert actual_cell == expected_cell, (
            f'{MINIMAP_MARK_FILE} Cell {cell_id} mismatch (radius={options.minimap_enemy_dot_radius:g}px)!'
        )
    print(
        f'[OK] Minimap enemy dots ({MINIMAP_MARK_FILE} Cells 13/14/15) verified: '
        f'radius {options.minimap_enemy_dot_radius:g} px '
        f'(diameter {options.minimap_enemy_dot_diameter} px normal / '
        f'{big_dot_size_for(options.minimap_enemy_dot_radius)} px big)'
        f'{" (vanilla)" if not options.minimap_enemy_dot_enabled else ""}.'
    )

    # 6d. Verify translation fixes (if enabled)
    if options.translation_fixes:
        iwa_font = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
        sys_font = parse_nftr(read_nfs('data/font/system.NFTR'))
        tx_res = verify_translation_fixes(patched, files, iwa_font, sys_font, clean, clean_files)
        if tx_res.get('checked_files', 0):
            print(f'[OK] Translation fixes verified: {tx_res}')

    # 7. Optional Capstone disassembly sanity check of ITCM Entry 2
    if actual_payload is not None:
        try:
            from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

            md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
            ret_labels = [k for k in ('normal_30', 'spr2_ret', 'sfs_ret') if k in labels]
            last_ret = max(labels[k] for k in ret_labels)
            code_end = (last_ret - ITCM_PATCH_BASE) + (6 if labels.get('normal_30') == last_ret else 2)
            insns = list(md.disasm(actual_payload[:code_end], ITCM_PATCH_BASE))
            assert len(insns) >= 10, f'Unexpectedly short ITCM disassembly ({len(insns)} insns)'
            print(f'[OK] Capstone disassembled {len(insns)} Thumb instructions cleanly ({code_end} code bytes)')
        except ImportError:
            print('[INFO] Capstone not installed; skipping disassembly check')

    # 8. Optional xdelta3 round-trip SHA-256 verification
    if xdelta_path is not None:
        xdelta_exe = shutil.which('xdelta3')
        assert xdelta_exe, 'xdelta3 not found on PATH'
        with tempfile.TemporaryDirectory() as td:
            rebuilt = Path(td) / 'rebuilt.nds'
            subprocess.run(
                [xdelta_exe, '-d', '-f', '-s', str(clean_rom_path), str(xdelta_path), str(rebuilt)],
                check=True,
            )
            h1 = hashlib.sha256(patched).hexdigest()
            h2 = hashlib.sha256(rebuilt.read_bytes()).hexdigest()
            assert h1 == h2, f'xdelta3 round-trip SHA-256 mismatch: {h1} != {h2}'
            print(f'[OK] xdelta3 round-trip SHA-256 verified: {h1}')

    print('\nALL VERIFICATION CHECKS PASSED!')


def main() -> None:
    parser = argparse.ArgumentParser(description='Verify patched SaGa 3 (NDS) QoL + 60 FPS ROM.')
    parser.add_argument(
        '--config',
        '-c',
        type=Path,
        default=None,
        help=f'Path to JSON config file (default: {DEFAULT_CONFIG_FILENAME} in repo root if present)',
    )
    parser.add_argument('--clean-rom', type=Path, default=None)
    parser.add_argument('--patched-rom', type=Path, default=None)
    parser.add_argument('--xdelta', type=Path, default=None)
    parser.add_argument('--no-xdelta', action='store_true')
    args = parser.parse_args()

    cfg_path = args.config
    if cfg_path is None:
        default_cfg = ROOT / DEFAULT_CONFIG_FILENAME
        if default_cfg.is_file():
            cfg_path = default_cfg
    cfg = load_config(cfg_path) if cfg_path is not None else PatchConfig()

    clean_rom = args.clean_rom or cfg.paths.input_rom
    patched_rom = args.patched_rom or cfg.paths.output_rom
    xdelta = None if args.no_xdelta else (args.xdelta or cfg.paths.xdelta)

    if clean_rom is None or patched_rom is None:
        parser.error('Provide --clean-rom and --patched-rom or configure them in patch_config.json.')

    verify(clean_rom, patched_rom, xdelta, options=cfg.options)


if __name__ == '__main__':
    main()
