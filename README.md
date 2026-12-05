# SaGa 3: Shadow or Light (NDS) — QoL, Speedup & Translation Fix Mod

A quality-of-life, speedup, and translation-fix mod for the **Cain & Easton West English Translation (v2.0.830 Beta)** of *SaGa 3: Champions of Time and Space — Shadow or Light* on Nintendo DS.

Works on real Nintendo DS / DSi / 3DS hardware (`TWiLight Menu++`, flashcards) and emulators (`melonDS`, `DeSmuME`). Your existing EN v2.0.830 Beta save files are **100% compatible**.

---

## What This Mod Does

Everything is designed to make the game feel faster, smoother, and cleaner **without breaking game balance**:

### Speed & Smoothness
- **Hold `R` in Battle for 2x Speed (60 FPS):** Battles run twice as fast while holding `R`. Music stays at normal speed, the play-time clock stays accurate, and it automatically turns off during wireless play or soft-reset (`L+R+START+SELECT`).
- **Hold `B` to Move Faster (+60% by default):** Hold `B` while exploring towns, fields, and dungeons to move faster.
  - **Fair enemy dodging:** Field enemies speed up by the exact same amount while you hold `B`, so you don't get an unfair dodging advantage.
  - **Fair lava floors:** Damage floors scale to match your speed, so crossing lava deals the exact same total damage as vanilla.
  - **Safe everywhere:** Automatically pauses during cutscenes, dialogue, and menus (`B` still works as Cancel normally).
- **Much Faster Menus, Fades & Loading:** Opening/closing the camp menu, entering shops and doors, sliding menu windows, and loading maps are all dramatically faster.

### Quality of Life
- **2x Enemy Draw Distance:** See roaming enemies from twice as far away in fields and dungeons, while keeping defeated enemy respawn rules 100% vanilla.
- **Cleaner Minimap Enemy Dots:** Slightly smaller normal and large enemy dots on the field minimap so crowded dungeon corridors are much easier to read.
- **English Home-Menu Title:** Replaces the Japanese Nintendo DS / DSi home-menu banner title with `SaGa 3: Shadow or Light` / `CHAMPIONS OF TIME AND SPACE` / `SQUARE ENIX`.

### EN v2.0.830 Translation & UI Fixes
- **Remaining Japanese Translated:** Translates leftover untranslated event scripts, side-events, NPC lines, tutorials, location subtitles, and UI strings across the game.
- **Bug & Message Fixes:** Fixes typos, broken text escape codes, and an inverted in-battle healing message.
- **Cleaner Text Boxes:** Re-wraps overflowing dialogue and menu lines so text fits neatly inside its window, and cleans up awkward mid-sentence page breaks without touching intentional dramatic pauses.

---

## How to Install (Easy Way)

You will need your own copy of the already-translated English v2.0.830 Beta ROM:
> `SaGa 3 - Champions of Time and Space - Shadow or Light (Japan) [T-En by Cain & Easton West v2.0.830 Beta] [n].nds`

1. Download the pre-built patch file:
   [`patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta`](patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta)
2. Open [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher) (Windows/macOS/Linux GUI):
   - **Original file:** select your EN v2.0.830 Beta `.nds` ROM.
   - **XDelta patch:** select `SaGa3_EN_v2.0.830_QoL_60fps.xdelta`.
   - Click **Apply patch**.
3. Copy the patched `.nds` file to your DSi/3DS SD card, flashcard, or emulator.
   - **Already mid-playthrough?** Just rename your existing `.sav` file to match the new `.nds` filename — it will load seamlessly.

*(Prefer the command line? Run `xdelta3 -d -s "SaGa3_EN_v2.0.830.nds" "patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta" "SaGa3_Modded.nds"`.)*

---

## Recommended Hardware & Emulator Settings

### Nintendo DSi / DSi XL / 3DS (`TWiLight Menu++` / `nds-bootstrap`)
Press **`Y`** on the ROM in TWiLight Menu++ and set:
- **ARM9 CPU Speed:** `133 MHz (TWL)` *(gives plenty of headroom for locked 60 FPS battles; normal 1x gameplay and audio are unaffected)*
- **VRAM Mode:** `DS mode`
- **Card Read DMA:** `On` *(or Default)*
- **Async Card Read:** **`Off`** *(recommended to avoid potential menu/loading freezes on `nds-bootstrap`)*

### DS / DS Lite (Flashcards) & Emulators (melonDS, DeSmuME)
- Works out of the box on original 4 MB DS hardware and all major emulators with no special settings required.

---

## Want to Customize Features? (Build from Source)

Don't want a specific tweak, or want to change the walking speed, draw distance, or minimap dot size? Every feature can be turned on/off or tuned in [`patch_config.json`](patch_config.json) — **no extra Python libraries required** (just Python 3.10+).

| Option | Default | What It Controls |
| --- | :---: | --- |
| `battle_r_60fps` | `true` | Hold `R` in battle for 2x speed (60 FPS) |
| `field_b_speed` | `true` | Hold `B` in fields/dungeons to move faster (synced with enemies & lava) |
| `field_b_speed_percent` | `60` | Walking speed boost while holding `B` (`1`–`200`; `60` = +60%, `100` = 2x) |
| `fast_loading_60fps` | `true` | Faster map loading and screen transitions |
| `fast_menus_and_fades` | `true` | Faster menu slides, Camp/Shop fades, and screen fades |
| `enemy_draw_distance_multiplier` | `2.0` | How far away roaming enemies appear (`1.0` = vanilla, up to `8.0`) |
| `english_banner_title` | `true` | Replaces the Japanese DS/DSi home-menu title with English |
| `minimap_enemy_dot_radius` | `3` | Minimap enemy dot radius in pixels (`0.5`–`4.0`; `4` = vanilla) |
| `translation_fixes` | `true` | Translates leftover Japanese lines and fixes text overflows, typos, and page breaks |

### Building Your Custom ROM
1. Edit [`patch_config.json`](patch_config.json) to your liking.
2. **Windows:** double-click or run [`build.bat`](build.bat) (builds the ROM and automatically verifies it).
3. **macOS / Linux / CLI:**
   ```bash
   python -m patcher.build --input-rom "path/to/SaGa3_EN_v2.0.830.nds" -o "path/to/SaGa3_Custom.nds" --config patch_config.json --no-xdelta
   ```

---

## Technical Documentation

Curious about the ARM9/OV9 Thumb assembly hooks, ITCM autoload injection, binary formats, or the complete patch table?
- [Technical Architecture & Reverse-Engineering Notes](docs/TECHNICAL.md)

---

## Legal & Credits

- This repository contains **no copyrighted game files or ROMs** — only original patcher code, documentation, and a binary delta patch.
- Built for the **Cain & Easton West English Translation v2.0.830 Beta** of *SaGa 3: Jikuu no Hasha — Shadow or Light* (Square Enix / Racjin).
- Released under the [MIT License](LICENSE).
