"""Self-contained Thumb-1 assembler and ITCM QoL / Native 60 FPS payload for SaGa 3 (NDS)."""

from __future__ import annotations

import struct

# ITCM Entry 2 placement (ARM9 Entry 0 ends at 0x01FFECE0; 32-byte aligned at 0x01FFED00).
# 0xF0 (240 bytes) leaves 0x1210 bytes (4,624 B) of ITCM free and leaves 0x14 (20 bytes)
# of clean zero headroom between the 24-byte ARM9 nitrocode footer and ARM7 @ 0x0013E400.
ITCM_PATCH_BASE = 0x01FFED00
ITCM_PATCH_SIZE = 0xF0
ITCM_PATCH_BSS_SIZE = 0x0

# ARM9 binary & NitroSDK constants (SaGa 3 EN v2.0.830 Beta, Game ID BZ3J):
ARM9_RAM_BASE = 0x02000000
ARM9_ORIG_SIZE = 0x13A2D8
ARM9_MODULE_PARAMS_VA = 0x02000B88
ARM9_FOOTER_SIZE = 24  # Two 12-byte NitroSDK 5.x nitrocode blocks (0xDEC00621)

# Core engine addresses (100% binary-verified on EN v2.0.830 Beta):
CLOCK_STEP_FRAME_VA = 0x0204E06C
G_CLOCK_VA = 0x0214626C       # +0x14 = vblanks_per_frame (2 = 30 FPS, 1 = 60 FPS)
G_APP_VA = 0x02148910         # *(g_app) + 0x70 = active_scene, +0x74 = scene_id
IS_WIRELESS_ACTIVE_VA = 0x02147A9C  # u8 flag read by IsWirelessActive() @ 0x020A6D38
REG_KEYINPUT_VA = 0x04000130  # Hardware key register (active-low)

# Scene IDs (verified from scene factory table @ 0x02127C70):
SCENE_ID_FIELD = 2            # CSceneField (OV9_4)
SCENE_ID_BATTLE = 3           # CSceneBattle (OV9_1)
SCENE_ID_CAMP = 7             # CSceneCamp (OV9_0)
SCENE_ID_CAMP_ALT = 14        # CSceneCamp alternate entry (OV9_0)

# Deterministic transition/loading states (verified from CSceneField & CSceneCamp):
FIELD_STATE_INIT = 0x00124F80  # [field + 0x34] == 0x00124F80: Map load / init / fade-in
FIELD_STATE_EXIT = 0x00124FD5  # [field + 0x34] == 0x00124FD5: Field exit / fade-out / unload
CAMP_STATE_FIRST = 0x00155CC2  # [camp + 0x44] in [0x00155CC2 .. 0x00155CCA]: init/fade/exit
CAMP_STATE_SPAN = 8            # inclusive unsigned delta (0..8 => 0x155CC2..0x155CCA; active >= 0x155CCB)

# ARM9 Thumb hook sites (EN v2.0.830 Beta):
#   1. 0x02000D3C: `bl #0x0204E06C` (Clock_StepFrame — ONLY caller in ARM9!)
HOOK_SITES: dict[str, tuple[int, bytes, str]] = {
    'clock_step': (0x02000D3C, bytes.fromhex('4df096f9'), 'fast_60fps_hook'),
}

# Overlay (OV9) Thumb hook sites (applied in-place to uncompressed overlays):
#   1. OV9_4 @ 0x02163770: replaces `movs r1, #0x14; ldrsh r1, [r0, r1]` in the symbol
#      initial/spawn draw-culling check. Scales positive draw_dist by 2x at read time
#      (clamped to 0x7FFF) without mutating SymbolInfo in RAM or save files.
#   2. OV9_4 @ 0x021639AC: replaces `movs r1, #0x14; ldrsh r2, [r6, r1]` in the per-frame
#      field symbol draw-culling & respawn check. Live enemies (`state != 8`) get 2x draw
#      distance (400 -> 800, or 2x any script/map value, clamped to 0x7FFF); defeated enemies
#      (`state == 8`) keep their exact unmodified vanilla distance so respawn stays 100% vanilla;
#      `-1` (infinite draw distance) is preserved unchanged.
OV9_HOOK_SITES: dict[str, tuple[int, int, bytes, str]] = {
    'ov9_4_sym_spawn_dist_2x': (4, 0x02163770, bytes.fromhex('1421415e'), 'sym_dist_2x_r1'),
    'ov9_4_sym_cull_respawn': (4, 0x021639AC, bytes.fromhex('1421725e'), 'sym_dist_check'),
}

# Surgical ARM9 patches for faster menus, fades, file loading & ITCM arena metadata:
#   - Fade::Start (0x02083DD4) & Fade::StartIfDifferent (0x02083E2C):
#       `lsls r2, r2, #0xc` (1.0x) -> `lsls r2, r2, #0xa` (4x faster smooth fade)
#   - BlendFade::Start (0x02083FEC):
#       `lsls r3, r3, #0xc` (1.0x) -> `lsls r3, r3, #0xa` (4x faster smooth blend fade)
#   - Sliding Menu Window (CSlideWindow::ctor @ 0x0208024A):
#       `movs r0, #4` (4-frame slide) -> `movs r0, #1` (1-frame snappy open/close)
#   - Async File Read Budget (0x0210EEE4):
#       `0x00002800` (10 KB/tick) -> `0x000A0000` (640 KB/tick = 64x higher for
#       CMemoryFile::AsyncReadStep @ 0x02028D64 & CNarcFile::AsyncReadStep @ 0x020BE458)
#   - Split Memory File Chunk Size (CSplitMemoryFile::ctor @ 0x02029114):
#       `lsls r1, r1, #0xa` (5 << 10 = 5 KB/tick) -> `lsls r1, r1, #0x10` (5 << 16 = 320 KB/tick)
#   - NitroSDK OS_GetInitArenaLo(OS_ARENA_ITCM) literal (0x02013A08):
#       `0x01FFECE0` -> `0x01FFEDF0` so ITCM arena metadata accurately reflects Entry 2.
FAST_MENU_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    'fade_start_4x': (0x02083DD4, bytes.fromhex('1203'), bytes.fromhex('9202')),
    'fade_start_if_diff_4x': (0x02083E2C, bytes.fromhex('1203'), bytes.fromhex('9202')),
    'blend_fade_start_4x': (0x02083FEC, bytes.fromhex('1b03'), bytes.fromhex('9b02')),
    'menu_slide_fast': (0x0208024A, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'async_load_budget_640kb': (0x0210EEE4, bytes.fromhex('00280000'), bytes.fromhex('00000a00')),
    'split_load_chunk_320kb': (0x02029114, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'itcm_arena_lo_end': (0x02013A08, bytes.fromhex('e0ecff01'), bytes.fromhex('f0edff01')),
}

# Surgical Overlay (OV9) patches (applied in-place to uncompressed overlay files):
#   - OV9_4 (Field Player B-button slow walk @ 0x02162358):
#       Vanilla holding B while moving sets bit 1 (`0x02`) of `[player + 0x514]` (slow walk).
#       Changing `beq #0x2162362` (`03 d0`) -> `b #0x2162362` (`03 e0`) disables B slow-walk
#       so holding B runs at full speed in native 60 FPS (2x) without affecting B = Cancel.
#   - OV9_0 (Camp fades & wait timers):
#       Reduces Camp fade-in (0x02167440/42: 5 -> 1), Camp fade-out (0x0216746A/6C: 5 -> 1),
#       Camp exit pre-wait (0x021677D4: 2 -> 1), and Camp submenu fades (0x02165376 & 0x02165394:
#       5 -> 1) so opening, browsing, and closing Camp is instant and snappy.
#   - OV9_2 (Shop fade @ 0x0215F96E):
#       Reduces shared Shop fade-in/fade-out duration from 5 frames to 1 frame.
OVERLAY_PATCHES: dict[str, tuple[int, int, bytes, bytes]] = {
    'ov9_4_b_no_slow_walk': (4, 0x02162358, bytes.fromhex('03d0'), bytes.fromhex('03e0')),
    'ov9_0_camp_fade_in': (0, 0x02167440, bytes.fromhex('0522'), bytes.fromhex('0122')),
    'ov9_0_camp_fade_in_wait': (0, 0x02167442, bytes.fromhex('0526'), bytes.fromhex('0126')),
    'ov9_0_camp_fade_out': (0, 0x0216746A, bytes.fromhex('0522'), bytes.fromhex('0122')),
    'ov9_0_camp_fade_out_wait': (0, 0x0216746C, bytes.fromhex('0526'), bytes.fromhex('0126')),
    'ov9_0_camp_exit_pre_wait': (0, 0x021677D4, bytes.fromhex('0221'), bytes.fromhex('0121')),
    'ov9_0_camp_sub_fade': (0, 0x02165376, bytes.fromhex('0522'), bytes.fromhex('0122')),
    'ov9_0_camp_sub_screen_fade': (0, 0x02165394, bytes.fromhex('0523'), bytes.fromhex('0123')),
    'ov9_2_shop_fade': (2, 0x0215F96E, bytes.fromhex('0522'), bytes.fromhex('0122')),
}


def encode_thumb_bl(src_pc: int, dst_addr: int) -> bytes:
    """Encode a 32-bit Thumb-1 BL instruction from `src_pc` to `dst_addr`."""
    off = dst_addr - (src_pc + 4)
    assert off % 2 == 0 and -0x400000 <= off < 0x400000, (
        f'BL out of range: {src_pc:#x} -> {dst_addr:#x}'
    )
    hi = (off >> 12) & 0x7FF
    lo = (off >> 1) & 0x7FF
    return struct.pack('<HH', 0xF000 | hi, 0xF800 | lo)


class ThumbAsm:
    """Minimal zero-dependency Thumb-1 assembler with automatic literal pool deduplication."""

    def __init__(self, base_addr: int) -> None:
        self.base = base_addr
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[str, int, tuple[int, str]]] = []
        self.pool: list[tuple[int, int, int]] = []

    @property
    def pc(self) -> int:
        return self.base + len(self.buf)

    def label(self, name: str) -> None:
        self.labels[name] = self.pc

    def emit16(self, hw: int) -> None:
        self.buf += struct.pack('<H', hw & 0xFFFF)

    def align4(self) -> None:
        if len(self.buf) % 4:
            self.emit16(0x46C0)  # nop (mov r8, r8)

    def push(self, regs_mask: int, lr: bool = False) -> None:
        self.emit16(0xB400 | (0x100 if lr else 0) | (regs_mask & 0xFF))

    def pop(self, regs_mask: int, pc: bool = False) -> None:
        self.emit16(0xBC00 | (0x100 if pc else 0) | (regs_mask & 0xFF))

    def movs_imm(self, rd: int, imm8: int) -> None:
        self.emit16(0x2000 | (rd << 8) | (imm8 & 0xFF))

    def cmp_imm(self, rn: int, imm8: int) -> None:
        self.emit16(0x2800 | (rn << 8) | (imm8 & 0xFF))

    def cmp_reg(self, rn: int, rm: int) -> None:
        self.emit16(0x4280 | (rm << 3) | rn)

    def adds_imm3(self, rd: int, rn: int, imm3: int) -> None:
        self.emit16(0x1C00 | ((imm3 & 0x7) << 6) | (rn << 3) | rd)

    def subs_reg(self, rd: int, rn: int, rm: int) -> None:
        self.emit16(0x1A00 | (rm << 6) | (rn << 3) | rd)

    def lsls_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x0000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def tst(self, rn: int, rm: int) -> None:
        self.emit16(0x4200 | (rm << 3) | rn)

    def ldr_imm(self, rd: int, rb: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.emit16(0x6800 | ((imm_bytes >> 2) << 6) | (rb << 3) | rd)

    def str_imm(self, rs: int, rb: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.emit16(0x6000 | ((imm_bytes >> 2) << 6) | (rb << 3) | rs)

    def ldrb_imm(self, rd: int, rb: int, imm5: int = 0) -> None:
        assert 0 <= imm5 <= 31
        self.emit16(0x7800 | (imm5 << 6) | (rb << 3) | rd)

    def ldrh_imm(self, rd: int, rb: int, imm_bytes: int = 0) -> None:
        assert imm_bytes % 2 == 0 and 0 <= imm_bytes <= 62
        self.emit16(0x8800 | ((imm_bytes >> 1) << 6) | (rb << 3) | rd)

    def ldrsh_reg(self, rd: int, rb: int, ro: int) -> None:
        self.emit16(0x5E00 | (ro << 6) | (rb << 3) | rd)

    def bl_abs(self, target: int) -> None:
        self.buf += encode_thumb_bl(self.pc, target)

    def bx_lr(self) -> None:
        self.emit16(0x4770)

    def b(self, lbl: str) -> None:
        self.fixups.append(('b', len(self.buf), (0, lbl)))
        self.emit16(0xE000)

    def b_cond(self, cond: int, lbl: str) -> None:
        self.fixups.append(('bcond', len(self.buf), (cond, lbl)))
        self.emit16(0xD000 | (cond << 8))

    def beq(self, lbl: str) -> None:
        self.b_cond(0x0, lbl)

    def bne(self, lbl: str) -> None:
        self.b_cond(0x1, lbl)

    def bls(self, lbl: str) -> None:
        self.b_cond(0x9, lbl)

    def ble(self, lbl: str) -> None:
        self.b_cond(0xD, lbl)

    def ldr_lit(self, rd: int, val: int) -> None:
        self.pool.append((len(self.buf), rd, val))
        self.emit16(0x4800 | (rd << 8))

    def finalize(self, total_size: int) -> bytes:
        self.align4()
        val_addrs: dict[int, int] = {}
        for pos, rd, val in self.pool:
            if val not in val_addrs:
                val_addrs[val] = self.pc
                self.buf += struct.pack('<I', val & 0xFFFFFFFF)
            lit_addr = val_addrs[val]
            src_pc = self.base + pos
            disp = lit_addr - ((src_pc + 4) & ~3)
            assert disp >= 0 and disp % 4 == 0 and disp <= 1020, (
                f'Literal pool out of range: {disp}'
            )
            struct.pack_into('<H', self.buf, pos, 0x4800 | (rd << 8) | (disp >> 2))

        for kind, pos, info in self.fixups:
            if kind == 'bcond':
                cond, lbl = info
                target = self.labels[lbl]
                src_pc = self.base + pos
                off = target - (src_pc + 4)
                assert off % 2 == 0 and -256 <= off <= 254, (
                    f'Bcond out of range: {off} -> {lbl}'
                )
                struct.pack_into('<H', self.buf, pos, 0xD000 | (cond << 8) | ((off >> 1) & 0xFF))
            elif kind == 'b':
                _, lbl = info
                target = self.labels[lbl]
                src_pc = self.base + pos
                off = target - (src_pc + 4)
                assert off % 2 == 0 and -2048 <= off <= 2046, (
                    f'B out of range: {off} -> {lbl}'
                )
                struct.pack_into('<H', self.buf, pos, 0xE000 | ((off >> 1) & 0x7FF))

        assert len(self.buf) <= total_size, (
            f'ITCM payload too large: {len(self.buf)} > {total_size}'
        )
        return bytes(self.buf) + b'\x00' * (total_size - len(self.buf))


def assemble_itcm_payload(base_addr: int = ITCM_PATCH_BASE) -> tuple[bytes, dict[str, int]]:
    """Assemble the ITCM Entry 2 payload containing all three hooks."""
    a = ThumbAsm(base_addr)

    # ------------------------------------------------------------------
    # 1. fast_60fps_hook (called from NitroMain @ 0x02000D3C)
    # ------------------------------------------------------------------
    a.label('fast_60fps_hook')
    a.push((1 << 4) | (1 << 5) | (1 << 6), lr=True)  # push {r4, r5, r6, lr} (8-byte stack aligned)

    # Check g_app != NULL
    a.ldr_lit(0, G_APP_VA)
    a.ldr_imm(0, 0, 0)                     # r0 = g_app
    a.cmp_imm(0, 0)
    a.beq('normal_30')

    # Guard 1: Soft-Reset combo (L + R + START + SELECT = 0x030C, active-low)
    a.ldr_lit(2, REG_KEYINPUT_VA)
    a.ldrh_imm(3, 2, 0)                    # r3 = REG_KEYINPUT (kept live!)
    a.movs_imm(1, 0xC3)
    a.lsls_imm(1, 1, 2)                    # r1 = 0x030C
    a.tst(3, 1)
    a.beq('normal_30')                     # all 4 held -> stay at 30 FPS

    # Guard 2: Wireless active flag (*(u8*)0x02147A9C != 0 -> stay at 30 FPS)
    a.ldr_lit(1, IS_WIRELESS_ACTIVE_VA)
    a.ldrb_imm(1, 1, 0)
    a.cmp_imm(1, 0)
    a.bne('normal_30')

    # Check active_scene = [g_app + 0x70]
    a.ldr_imm(4, 0, 0x70)                  # r4 = active_scene
    a.cmp_imm(4, 0)
    a.beq('do_60fps')                      # scene swap / overlay load -> auto 60 FPS!

    # Check scene_id = [g_app + 0x74]
    a.ldr_imm(1, 0, 0x74)                  # r1 = scene_id
    a.cmp_imm(1, SCENE_ID_BATTLE)
    a.beq('in_battle')
    a.cmp_imm(1, SCENE_ID_FIELD)
    a.beq('in_field')
    a.cmp_imm(1, SCENE_ID_CAMP)
    a.beq('in_camp')
    a.cmp_imm(1, SCENE_ID_CAMP_ALT)
    a.bne('normal_30')

    # Camp (scene_id == 7 or 14): auto-60fps strictly in init/fade/exit states 0x155CC2..0x155CCA
    a.label('in_camp')
    a.ldr_imm(1, 4, 0x44)                  # r1 = [camp + 0x44] (sub-state)
    a.ldr_lit(2, CAMP_STATE_FIRST)
    a.subs_reg(1, 1, 2)                    # unsigned delta from 0x00155CC2
    a.cmp_imm(1, CAMP_STATE_SPAN)
    a.bls('do_60fps')                      # 0x00155CC2..0x00155CCA -> auto 60 FPS
    a.b('normal_30')

    # Field (scene_id == 2): auto-60fps in Init (0x00124F80) / Exit (0x00124FD5), or Hold B
    a.label('in_field')
    a.ldr_imm(1, 4, 0x34)                  # r1 = [field + 0x34] (major state)
    a.ldr_lit(2, FIELD_STATE_INIT)
    a.cmp_reg(1, 2)
    a.beq('do_60fps')
    a.ldr_lit(2, FIELD_STATE_EXIT)
    a.cmp_reg(1, 2)
    a.beq('do_60fps')
    a.movs_imm(1, 0x02)                    # bit 1 = B button (active-low)
    a.tst(3, 1)
    a.beq('do_60fps')
    a.b('normal_30')

    # Battle (scene_id == 3): Hold R (bit 8 = 0x0100, active-low)
    a.label('in_battle')
    a.movs_imm(1, 1)
    a.lsls_imm(1, 1, 8)                    # r1 = 0x0100 (R button)
    a.tst(3, 1)
    a.bne('normal_30')

    # Step 1 VBlank (native 60 FPS = 2.0x) and restore exact original vblanks_per_frame.
    # If vanilla already set <= 1 (e.g. w16f01a01 Talon/Steslos 60 FPS mode), leave untouched!
    a.label('do_60fps')
    a.ldr_lit(4, G_CLOCK_VA)
    a.ldr_imm(5, 4, 0x14)                  # r5 = current g_clock.vblanks_per_frame
    a.cmp_imm(5, 1)
    a.bls('normal_30')                     # already <= 1 -> preserve vanilla 60 FPS mode
    a.movs_imm(0, 1)
    a.str_imm(0, 4, 0x14)                  # g_clock.vblanks_per_frame = 1
    a.bl_abs(CLOCK_STEP_FRAME_VA)
    a.str_imm(5, 4, 0x14)                  # restore exact original g_clock.vblanks_per_frame
    a.pop((1 << 4) | (1 << 5) | (1 << 6), pc=True)

    a.label('normal_30')
    a.bl_abs(CLOCK_STEP_FRAME_VA)
    a.pop((1 << 4) | (1 << 5) | (1 << 6), pc=True)

    # ------------------------------------------------------------------
    # 2. sym_dist_2x_r1 (called from OV9_4 @ 0x02163770)
    #    Replaces: `movs r1, #0x14; ldrsh r1, [r0, r1]`
    #    Live output: r1 (r0 and r2 are dead at 0x02163774; r0 preserved).
    # ------------------------------------------------------------------
    a.label('sym_dist_2x_r1')
    a.movs_imm(1, 0x14)
    a.ldrsh_reg(1, 0, 1)                   # r1 = sym->draw_dist (vanilla)
    a.cmp_imm(1, 0)
    a.ble('sym_r1_ret')                    # preserve -1 / <= 0
    a.lsls_imm(1, 1, 1)                    # r1 *= 2 (live enemies -> 2x draw dist)
    a.ldr_lit(2, 0x7FFF)
    a.cmp_reg(1, 2)
    a.bls('sym_r1_ret')                    # unsigned <= 0x7FFF
    a.adds_imm3(1, 2, 0)                   # clamp to 0x7FFF
    a.label('sym_r1_ret')
    a.bx_lr()

    # ------------------------------------------------------------------
    # 3. sym_dist_check (called from OV9_4 @ 0x021639AC)
    #    Replaces: `movs r1, #0x14; ldrsh r2, [r6, r1]`
    #    Live outputs: r1 (= 0x14, used by `subs r1, #0x15` -> -1), r2 (effective dist),
    #                  r0 (untouched dx). r3 is dead at 0x021639AC.
    # ------------------------------------------------------------------
    a.label('sym_dist_check')
    a.movs_imm(1, 0x14)
    a.ldrsh_reg(2, 6, 1)                   # r2 = sym->draw_dist (vanilla)
    a.cmp_imm(2, 0)
    a.ble('sym_r2_ret')                    # preserve -1 (infinite) / <= 0
    a.ldr_imm(3, 6, 0x0C)                  # r3 = sym->state
    a.cmp_imm(3, 8)                        # state == 8 (defeated / respawn)?
    a.beq('sym_r2_ret')                    # defeated enemy -> keep exact vanilla dist!
    a.lsls_imm(2, 2, 1)                    # live enemy -> 2x draw distance
    a.ldr_lit(3, 0x7FFF)
    a.cmp_reg(2, 3)
    a.bls('sym_r2_ret')                    # unsigned <= 0x7FFF
    a.adds_imm3(2, 3, 0)                   # clamp to 0x7FFF
    a.label('sym_r2_ret')
    a.bx_lr()

    payload = a.finalize(ITCM_PATCH_SIZE)
    return payload, dict(a.labels)
