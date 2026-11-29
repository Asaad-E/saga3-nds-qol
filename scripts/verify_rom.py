"""Independent binary integrity verifier for the SaGa 3 (NDS) QoL + Native 60 FPS ROM."""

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

from patcher.nitrofs import crc16_nds, parse_overlay_table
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
    encode_thumb_bl,
)


def decode_thumb_bl(src_pc: int, raw4: bytes) -> int:
    hw1, hw2 = struct.unpack('<HH', raw4)
    assert (hw1 & 0xF800) == 0xF000 and (hw2 & 0xF800) == 0xF800, f'Not a BL @ {src_pc:#x}: {raw4.hex()}'
    s = (hw1 & 0x7FF) << 12
    if s & (1 << 22):
        s -= 1 << 23
    return src_pc + 4 + s + ((hw2 & 0x7FF) << 1)


def verify(clean_rom_path: Path, patched_rom_path: Path, xdelta_path: Path | None) -> None:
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
    arm9_off, arm9_entry, arm9_ram, arm9_sz = struct.unpack_from('<4I', patched, 0x20)
    arm7_off, _a7_e, _a7_r, arm7_sz = struct.unpack_from('<4I', patched, 0x30)
    fnt_off, fnt_sz, fat_off, fat_sz = struct.unpack_from('<4I', patched, 0x40)
    ovt9_off, ovt9_sz = struct.unpack_from('<2I', patched, 0x50)
    clean_ovt9_off, clean_ovt9_sz = struct.unpack_from('<2I', clean, 0x50)

    expected_arm9_sz = ARM9_ORIG_SIZE + ITCM_PATCH_SIZE + 12
    assert arm9_ram == ARM9_RAM_BASE and arm9_sz == expected_arm9_sz, (
        f'ARM9 size {arm9_sz:#x} != expected {expected_arm9_sz:#x}'
    )
    new_footer_off = arm9_off + arm9_sz
    old_footer_off = arm9_off + ARM9_ORIG_SIZE
    assert patched[new_footer_off : new_footer_off + ARM9_FOOTER_SIZE] == clean[
        old_footer_off : old_footer_off + ARM9_FOOTER_SIZE
    ], 'ARM9 24-byte nitrocode footer mismatch!'
    gap_end = arm7_off
    gap = patched[new_footer_off + ARM9_FOOTER_SIZE : gap_end]
    assert len(gap) == 0x14 and all(b == 0 for b in gap), f'Unexpected gap before ARM7: len={len(gap):#x}'
    assert ovt9_sz == clean_ovt9_sz
    assert patched[ovt9_off : ovt9_off + ovt9_sz] == clean[clean_ovt9_off : clean_ovt9_off + clean_ovt9_sz], (
        'Relocated OVT9 bytes differ from clean OVT9!'
    )
    print(
        f'[OK] ARM9={arm9_sz:#x}, 24B footer intact, {len(gap)}B clean gap before ARM7, '
        f'OVT9 relocated cleanly to {ovt9_off:#x}'
    )

    # 3. Verify ARM7, FNT, FAT are 100% byte-identical
    assert patched[arm7_off : arm7_off + arm7_sz] == clean[arm7_off : arm7_off + arm7_sz], 'ARM7 modified!'
    assert patched[fnt_off : fnt_off + fnt_sz] == clean[fnt_off : fnt_off + fnt_sz], 'FNT modified!'
    assert patched[fat_off : fat_off + fat_sz] == clean[fat_off : fat_off + fat_sz], 'FAT modified!'
    print('[OK] ARM7, FNT, and FAT are 100% byte-identical to clean ROM')

    # 4. Autoload table (3 entries) & ITCM Entry 2 payload
    arm9 = patched[arm9_off : arm9_off + arm9_sz]
    mp_off = ARM9_MODULE_PARAMS_VA - ARM9_RAM_BASE
    al_s, al_e, al_d, bss_s, bss_e, comp_e = struct.unpack_from('<6I', arm9, mp_off)
    assert comp_e == 0, 'ARM9 comp_end must be 0'
    assert al_e - al_s == 36, f'Expected 3 autoload entries (36 B), got {al_e - al_s}'
    assert al_e == ARM9_RAM_BASE + arm9_sz
    entries = [struct.unpack_from('<3I', arm9, (al_s - ARM9_RAM_BASE) + i * 12) for i in range(3)]
    assert entries[2] == (ITCM_PATCH_BASE, ITCM_PATCH_SIZE, ITCM_PATCH_BSS_SIZE), (
        f'Unexpected Entry 2: {entries[2]}'
    )
    expected_payload, labels = assemble_itcm_payload(ITCM_PATCH_BASE)
    actual_payload = arm9[(al_s - ARM9_RAM_BASE) - ITCM_PATCH_SIZE : (al_s - ARM9_RAM_BASE)]
    assert actual_payload == expected_payload, 'ITCM Entry 2 payload bytes mismatch!'
    print(f'[OK] 3-entry autoload table & ITCM Entry 2 @ {ITCM_PATCH_BASE:#010x} verified ({ITCM_PATCH_SIZE} B)')

    # 5. Verify ALL ARM9 patches & hooks
    for name, (va, _orig, repl) in FAST_MENU_PATCHES.items():
        off = va - ARM9_RAM_BASE
        got = arm9[off : off + len(repl)]
        assert got == repl, f'ARM9 patch {name} @ {va:#x}: got {got.hex()}, expected {repl.hex()}'
    for name, (va, _orig, target_label) in HOOK_SITES.items():
        off = va - ARM9_RAM_BASE
        got = arm9[off : off + 4]
        expected_bl = encode_thumb_bl(va, labels[target_label])
        assert got == expected_bl, f'ARM9 hook {name} @ {va:#x} mismatch'
        assert decode_thumb_bl(va, got) == labels[target_label]
    print(f'[OK] All {len(FAST_MENU_PATCHES)} ARM9 patches and {len(HOOK_SITES)} ARM9 hook verified')

    # 6. Verify ALL OV9 patches & hooks + ensure NO other bytes in clean ROM range were altered
    ov_by_id = {ov['ov_id']: ov for ov in parse_overlay_table(patched)}
    allowed_ov_diffs: set[int] = set()

    for name, (ov_id, va, _orig, repl) in OVERLAY_PATCHES.items():
        ov = ov_by_id[ov_id]
        pos = ov['rom_start'] + (va - ov['ram_addr'])
        got = patched[pos : pos + len(repl)]
        assert got == repl, f'OV9_{ov_id} patch {name} @ {va:#x}: got {got.hex()}, expected {repl.hex()}'
        allowed_ov_diffs.update(range(pos, pos + len(repl)))

    for name, (ov_id, va, _orig, target_label) in OV9_HOOK_SITES.items():
        ov = ov_by_id[ov_id]
        pos = ov['rom_start'] + (va - ov['ram_addr'])
        got = patched[pos : pos + 4]
        expected_bl = encode_thumb_bl(va, labels[target_label])
        assert got == expected_bl, f'OV9_{ov_id} hook {name} @ {va:#x} mismatch'
        assert decode_thumb_bl(va, got) == labels[target_label]
        allowed_ov_diffs.update(range(pos, pos + 4))

    # Strict byte-diff check on everything after ARM7 start up to clean ROM end
    stray_diffs = [
        i
        for i in range(arm7_off, len(clean))
        if patched[i] != clean[i] and i not in allowed_ov_diffs
    ]
    assert not stray_diffs, f'Found {len(stray_diffs)} unexpected stray diffs after ARM7 (first: {stray_diffs[:8]})'
    print(
        f'[OK] All {len(OVERLAY_PATCHES)} OV9 patches and {len(OV9_HOOK_SITES)} OV9 hooks verified '
        f'(0 stray diffs across {len(clean) - arm7_off:,} post-ARM7 bytes!)'
    )

    # 7. Optional Capstone disassembly sanity check of ITCM Entry 2
    try:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        code_end = labels['sym_r2_ret'] + 2 - ITCM_PATCH_BASE
        insns = list(md.disasm(actual_payload[:code_end], ITCM_PATCH_BASE))
        assert len(insns) >= 40, f'Unexpectedly short ITCM disassembly ({len(insns)} insns)'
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
    parser.add_argument('--clean-rom', required=True, type=Path)
    parser.add_argument('--patched-rom', required=True, type=Path)
    parser.add_argument('--xdelta', type=Path, default=None)
    args = parser.parse_args()
    verify(args.clean_rom, args.patched_rom, args.xdelta)


if __name__ == '__main__':
    main()
