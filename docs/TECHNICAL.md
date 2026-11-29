# SaGa 3 (NDS) QoL & Native 60 FPS — Technical Documentation

Target ROM: **SaGa 3: Champions of Time and Space — Shadow or Light** (English Fan Translation **v2.0.830 Beta** by Cain & Easton West, Game ID `BZ3J`, NitroSDK 5.5, NTR-only `unitCode = 0x00`).

---

## 1. ROM & ITCM Autoload Layout

- **ARM9 binary:** ROM `0x00004000`, RAM `0x02000000`, uncompressed (`comp_end = 0`), original size `0x13A2D8` (ends at `0x0013E2D8`).
- **ARM9 nitrocode footer:** 24 bytes (`0x18`) at `0x0013E2D8..0x0013E2F0` containing two NitroSDK 5.x `0xDEC00621` descriptors (`moduleParams @ 0x02000B88` and `ltdModuleParams @ 0x02000AD8`). Preserved verbatim immediately after the expanded ARM9 binary.
- **OVT9 relocation:** In the vanilla ROM, the 192-byte ARM9 overlay table (`OVT9`) sits immediately after the ARM9 footer at `0x0013E2F0..0x0013E3B0`, leaving only `0x50` bytes before `ARM7 @ 0x0013E400`. Relocating `OVT9` verbatim to the 512-byte-aligned end of the ROM (`0x07581600`) and updating `header[0x50]` (`arm9_ovt_off`), `header[0x80]` (`used_rom_size = 0x07581800 <= 0x08000000` cart capacity), and `header[0x15E]` (`HeaderCRC16`) frees `0x128` bytes (`0x0013E2D8..0x0013E400`) without moving `ARM7`, `FNT`, `FAT`, or any NitroFS file.
- **ITCM Entry 2 (injected when `needs_itcm == True`):**
  - Vanilla Entry 0 (ITCM) occupies `0x01FF8000..0x01FFECE0` (`0x1320` = 4,896 bytes free).
  - Entry 2 is appended to the ARM9 autoload table at **`0x01FFED00`** (32-byte aligned), size **`0x100` (256 bytes)**, BSS `0`, leaving 4,608 bytes of ITCM free and 4 zero-padded bytes between the new ARM9 footer (`0x0013E3FC`) and `ARM7 @ 0x0013E400`.
  - NitroSDK `OS_GetInitArenaLo(OS_ARENA_ITCM)` literal (`ARM9 @ 0x02013A08`) is updated from `0x01FFECE0` to `0x01FFEE00`.

---

## 2. ITCM Hooks (`0x01FFED00..0x01FFEE00`)

### 2.1 `fast_60fps_hook` (Hooked at `ARM9 @ 0x02000D3C`)

Replaces the sole `bl #0x0204E06C` (`Clock_StepFrame`) call in `NitroMain` (emitted when `battle_r_60fps` or `fast_loading_60fps` is enabled).

- `g_clock` (`0x0214626C`) sets `vblanks_per_frame` (`[g_clock + 0x14]`) to `2` (30 FPS) at boot (`0x02000CFE`).
- When active, the hook reads the current `[g_clock + 0x14]` first: if it is already `<= 1` (e.g., vanilla native 60 FPS sections such as the `w16f01a01` Talon/Steslos controller in `OV9_4`), it leaves `g_clock` completely untouched; otherwise it temporarily sets `[g_clock + 0x14] = 1`, invokes `Clock_StepFrame`, and restores the exact original value.
- **Safety guards:**
  1. `g_app` (`*(u32*)0x02148910`) must be non-null.
  2. Soft-Reset (`REG_KEYINPUT @ 0x04000130`, active-low mask `0x030C` = `L + R + START + SELECT`) forces 30 FPS.
  3. Wireless (`*(u8*)0x02147A9C`, backing `IsWirelessActive @ 0x020A6D38`) != 0 forces 30 FPS.
- **Activation rules:**
  - `active_scene` (`[g_app + 0x70]`) == `NULL` → auto 60 FPS (overlay/scene swap, when `fast_loading_60fps` is enabled).
  - `scene_id` (`[g_app + 0x74]`) == `3` (`CSceneBattle`, `OV9_1`) → 60 FPS while holding hardware **`R`** (`0x0100`, when `battle_r_60fps` is enabled).
  - `scene_id == 2` (`CSceneField`, `OV9_4`) → auto 60 FPS when `[field + 0x34]` is `0x00124F80` (Field Init/Load/Fade-in) or `0x00124FD5` (Field Exit/Fade-out/Unload); active Field stays at rock-solid 30 FPS (Hold `B` uses synced speed scaling in Section 2.3).
  - `scene_id == 7` or `14` (`CSceneCamp`, `OV9_0`) → auto 60 FPS strictly when `[camp + 0x44]` is in `0x00155CC2..0x00155CCA` (Camp init/load/fade/exit states; active Camp menus are `>= 0x00155CCB`).

### 2.2 `sym_dist_spawn` & `sym_dist_cull` (Hooked at `OV9_4 @ 0x02163770` & `0x021639AC`)

Configurable read-time draw-distance scaling (`enemy_draw_distance_multiplier` in `1.0..8.0`, default `2.0×`) for Field enemy symbols (`SymbolInfo` field `+0x14`, vanilla default `400` from `SymbolInfo::ctor @ 0x0209428C` and `SymbolInfo::Reset @ 0x02094338`):

- `OV9_4 @ 0x02163770` (spawn draw-cull check): scales positive `draw_dist` via `scale_pos_r2` (Q6/Q5/Q4 fixed-point multiply, unsigned clamped to `0x7FFF`), preserving `-1` (infinite).
- `OV9_4 @ 0x021639AC` (per-frame draw-cull & respawn check): inspects `SymbolInfo->state` (`[r6 + 0x0C]`). If `state == 8` (defeated enemy waiting to respawn), returns the exact unmodified vanilla `draw_dist`. Otherwise scales positive `draw_dist` via `scale_pos_r2` while preserving `r1 == 0x14` (required by the caller's `subs r1, #0x15` → `-1` infinite check).
- Because scaling happens at read time in `OV9_4`, `SymbolInfo` in RAM and save files stays 100% vanilla, and both default (`400 → 800` at `2.0×`) and script/map-configured distances scale cleanly.

### 2.3 `scale_field_speed`, `field_sym_spd_a`, `field_sym_spd_c` (Hooked at `OV9_4 @ 0x021601EC`, `0x02160478`, `0x02161388`, `0x021601F8`)

Rock-solid 30 FPS synced Field Hold-`B` movement boost (`field_b_speed_percent` in `1..200`, default `+60%` = `1.602×`):

- Active strictly when: hardware `B` (`0x0002`) is held, not soft-resetting (`(keys & 0x030C) != 0`), `CSceneField` state `[field + 0x34] == 0x00124F86` (`FIELD_STATE_ACTIVE`), and event flag 0 is clear (`(*(u32*)(*(u32*)0x0214E2A0) & 1) == 0`, where `0x0214E2A0 = &g_EventFlagsObj + 4`).
- Scales `r0` identically via Q7 (`1..99%`), `lsls #1` (`100%`), or Q6 (`101..200%`) fixed-point across Player (`0x021601EC`), the shared Enemy Symbol movement helper `0x021603F0` (`0x02160478`), and Enemy Symbol commit (`0x02161388`).
- **Lava / Damage-Floor Compensation (`OV9_4 @ 0x0215F73A` → `0x0215F79C` → `0x021601F4`):** Deduplicates the four identical `bl #0x215f694; pop {r1-r7, pc}` tails in `UpdateLavaFloorDamage (0x0215F6D8)` to check `[player + 0x514] & 1` (active movement flag) and, when moving, routes the per-loop `-0x1000` (`-1.0` HP in FX32) delta through `scale_field_speed` via `0x021601F4..0x021601FF` (inside the dead B-slow-walk gap, using zero extra ITCM bytes). Standing still on lava remains `1.0×`; crossing lava with `B` held loses the exact vanilla HP to 1/4096 HP precision.
- `OV9_4 @ 0x02161422` (`beq #0x2161436` → `nop`) enables the engine's built-in `0x2800` collision sub-stepper for the Player so boosted speeds never clip through walls.

---

## 3. Complete Surgical Patch Table

### ARM9 Patches

| Name | RAM Address | Original | Patched | Effect |
| --- | --- | --- | --- | --- |
| `clock_step` (BL hook) | `0x02000D3C` | `4df096f9` | `bl fast_60fps_hook` | Native 60 FPS controller |
| `fade_start_4x` | `0x02083DD4` | `1203` | `9202` | `Fade::Start` `<< 12` → `<< 10` (4× faster) |
| `fade_start_if_diff_4x` | `0x02083E2C` | `1203` | `9202` | `Fade::StartIfDifferent` `<< 12` → `<< 10` (4× faster) |
| `blend_fade_start_4x` | `0x02083FEC` | `1b03` | `9b02` | `BlendFade::Start` `<< 12` → `<< 10` (4× faster) |
| `menu_slide_fast` | `0x0208024A` | `0420` | `0120` | `CSlideWindow::ctor` 4 frames → 1 frame |
| `async_load_budget_640kb` | `0x0210EEE4` | `00280000` | `00000a00` | Async loader budget 10 KB → 640 KB/tick |
| `split_load_chunk_320kb` | `0x02029114` | `8902` | `0904` | `CSplitMemoryFile::ctor` `5 << 10` → `5 << 16` (320 KB) |
| `itcm_arena_lo_end` | `0x02013A08` | `e0ecff01` | `00eeff01` | `OS_GetInitArenaLo(ITCM)` updated past Entry 2 (`0x01FFEE00`) |

### Overlay (OV9) Patches (All Uncompressed, Patched In-Place)

| Name | Overlay | RAM Address | Original | Patched | Effect |
| --- | --- | --- | --- | --- | --- |
| `ov9_4_player_spd_pre` | `OV9_4` (Field) | `0x021601E0` | `0dd18007...` (12 B) | `02d1281c02e0c04601208003` | Routes Player speed (`r5` / `0x4000`) into `r0` before `bl scale_field_speed` |
| `ov9_4_player_b_speed` | `OV9_4` (Field) | `0x021601EC` | `7a480022` | `bl scale_field_speed` | Scales Player speed while holding `B` in active free-roam at 30 FPS |
| `ov9_4_player_spd_post` | `OV9_4` (Field) | `0x021601F0` | `805e0028` | `0e9007e0` | Stores scaled speed to `[sp, #0x38]` and branches to `0x02160204` |
| `ov9_4_sym_speed_a` | `OV9_4` (Field) | `0x02160478` | `0a988002` | `bl field_sym_spd_a` | Syncs Enemy Symbol movement helper (`0x021603F0`) to Hold-`B` speed |
| `ov9_4_sym_speed_c` | `OV9_4` (Field) | `0x02161388` | `80150002` | `bl field_sym_spd_c` | Syncs Enemy Symbol velocity commit to Hold-`B` speed |
| `ov9_4_player_substep_col` | `OV9_4` (Field) | `0x02161422` | `08d0` | `c046` (`nop`) | Enables built-in `0x2800` collision sub-stepper for Player (zero wall clipping) |
| `ov9_4_b_no_slow_walk` | `OV9_4` (Field) | `0x02162358` | `03d0` | `03e0` | Disables Field B-button slow-walk (`beq` → `b`) |
| `ov9_4_sym_spawn_dist` | `OV9_4` (Field) | `0x02163770` | `1421415e` | `bl sym_dist_spawn` | Configurable read-time live symbol spawn draw distance |
| `ov9_4_sym_cull_respawn` | `OV9_4` (Field) | `0x021639AC` | `1421725e` | `bl sym_dist_cull` | Configurable read-time live symbol draw distance; vanilla `state == 8` respawn |
| `ov9_0_camp_fade_in` | `OV9_0` (Camp) | `0x02167440` | `0522` | `0122` | Camp fade-in 5 → 1 frame |
| `ov9_0_camp_fade_in_wait` | `OV9_0` (Camp) | `0x02167442` | `0526` | `0126` | Camp fade-in wait timer 5 → 1 frame |
| `ov9_0_camp_fade_out` | `OV9_0` (Camp) | `0x0216746A` | `0522` | `0122` | Camp fade-out 5 → 1 frame |
| `ov9_0_camp_fade_out_wait` | `OV9_0` (Camp) | `0x0216746C` | `0526` | `0126` | Camp fade-out wait timer 5 → 1 frame |
| `ov9_0_camp_exit_pre_wait` | `OV9_0` (Camp) | `0x021677D4` | `0221` | `0121` | Camp exit pre-wait 2 → 1 frame |
| `ov9_0_camp_sub_fade` | `OV9_0` (Camp) | `0x02165376` | `0522` | `0122` | Camp submenu fade 5 → 1 frame |
| `ov9_0_camp_sub_screen_fade` | `OV9_0` (Camp) | `0x02165394` | `0523` | `0123` | Camp per-screen submenu fade 5 → 1 frame |
| `ov9_2_shop_fade` | `OV9_2` (Shop) | `0x0215F96E` | `0522` | `0122` | Shop fade-in/out 5 → 1 frame |

### NDS Banner (`0x00166E00..0x00167640`, Version `0x0001`)

When `english_banner_title` is enabled, all 6 UTF-16LE title slots (`+0x240..+0x83F`, `JP/EN/FR/DE/IT/ES`) are updated in-place from the vanilla Japanese string (`サガ3じくうのはしゃ\nShadow or Light\nSQUARE ENIX`) to `SaGa 3: Shadow or Light\nChampions of Time and Space\nSQUARE ENIX`, and Banner CRC16 (`+0x02`, covering `+0x020..+0x83F`) is recalculated while keeping the icon bitmap and palette (`+0x020..+0x23F`) 100% untouched.

### Appended NitroFS Patches (`compact_minimap_enemy_dot` & `translation_fixes`)

Modified NitroFS files (`data/menu/field/mark.NCGR`, `evt_plc_nam.bin`, `subevent_message.bin`, 3 `.msb` UI tables, and 206 LZ11-compressed `DCPB` `.scripb` files) are appended on 512-byte boundaries after the relocated `OVT9`, updating only their respective FAT entries and `header[0x80]` (`used_rom_size`). `ARM7`, `FNT`, and all untouched NitroFS files remain 100% byte-identical.
