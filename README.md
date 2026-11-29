# SaGa 3: Champions of Time and Space — Shadow or Light (NDS) — QoL & Native 60 FPS Mod

A clean, pure Quality-of-Life (QoL) patch for **SaGa 3: Champions of Time and Space — Shadow or Light** on Nintendo DS (English Fan Translation **v2.0.830 Beta** by Cain & Easton West, Game ID `BZ3J`).

All patches are **100% pure QoL** — zero balance, combat math, encounter rate, aggro radius, or defeated-enemy respawn changes. Works on real Nintendo DS / DSi / 3DS hardware (flashcards & TWiLightMenu++) and emulators (melonDS, DeSmuME).

## Features

1. **Native 60 FPS Battle & Transitions + Synced 30 FPS Field Fast-Walk**
   - **Hold `R` in Battle** to double combat speed cleanly at native 60 FPS (2.0× speed, 1× BGM, exact play-time clock).
   - **Hold `B` on the Field** for **synced Player + Enemy movement boost at rock-solid 30 FPS** (configurable `+1%` to `+200%`, default **`+30%`** / `1.297×`; replaces vanilla `B` slow-walk while keeping `B` = Cancel intact in menus, shops, battle, and dialogue).
     - Scales both Player (`OV9_4 @ 0x021601EC`) and Field Enemy Symbols (`OV9_4 @ 0x02160478, 0x02161388`) identically so monster dodging remains 100% fair, enables the engine's built-in `0x2800` collision sub-stepper (`OV9_4 @ 0x02161422`) to prevent wall clipping, and stays strictly gated on active free-roam (`state == 0x00124F86`, no active event/cutscene).
   - **Automatic 60 FPS during Loading & Scene Transitions** — runs strictly during overlay/scene swaps and `Field ↔ Camp` init/fade/exit states, returning immediately to 30 FPS in active gameplay and menus.
   - Hardware-safe: guards Soft-Reset (`L + R + START + SELECT`) and DS Wireless (`IsWirelessActive`), never distorts BGM pitch, and preserves exact play-time clock counting.

2. **Instant Menus, Fades & Faster Loading Screens**
   - **4× faster screen fades** (`Fade::Start`, `Fade::StartIfDifferent`, `BlendFade::Start`).
   - **1-frame snappy menu window slides** (`CSlideWindow`, reduced from 4 frames to 1 frame).
   - **1-frame Camp & Shop transitions** (`CSceneCamp` fade-in/fade-out/submenu fades and `CSceneShop` fades reduced from 5 frames to 1 frame).
   - **64× higher async file loading budget** (10 KB/tick → 640 KB/tick) and **64× larger split-file chunks** (5 KB/tick → 320 KB/tick) for drastically shorter map & menu loading screens.

3. **Configurable Field Enemy Symbol Draw Distance (`1.0×..8.0×`, Default `2.0×`, 100% Vanilla Respawn & Aggro)**
   - Scales the visible draw distance of live field enemy symbols at read time (`400 → 800` units at `2.0×`, and `mult×` any map/script-configured distance, clamped safely to `0x7FFF`, preserving `-1` infinite draw distance).
   - Decoupled at read time so **defeated enemies (`state == 8`) keep their exact unmodified vanilla distance** — respawn rules, enemy aggro, and save files remain 100% vanilla.

4. **English NDS / DSi Home-Menu Banner Title**
   - Replaces the Japanese banner title (`サガ3じくうのはしゃ`) across all 6 language slots (`JP/EN/FR/DE/IT/ES`) with `SaGa 3: Shadow or Light / Champions of Time and Space / SQUARE ENIX` (matching SaGa 2's English DSi menu presentation) and updates the NDS Banner CRC16 while preserving the original icon bitmap and palette byte-for-byte.

## Quick Start (Applying the `.xdelta` Patch)

> **Note:** No copyrighted ROM files are included in this repository. You must supply your own clean ROM of **SaGa 3 - Champions of Time and Space - Shadow or Light (Japan) [T-En by Cain & Easton West v2.0.830 Beta]**.

Using **Delta Patcher** (GUI) or `xdelta3` (CLI):

```bash
xdelta3 -d -s "SaGa 3 (EN v2.0.830 Beta).nds" \
  patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta \
  "SaGa 3 (EN v2.0.830 + QoL 60fps).nds"
```

## Building from Source (Configurable via `patch_config.json`)

Requires Python 3.10+ (stdlib only; `capstone` is optional for disassembly verification and `xdelta3` is optional for generating `.xdelta` patches).

Every feature can be toggled or tuned in [`patch_config.json`](patch_config.json):

| Option | Default | Description |
| --- | --- | --- |
| `battle_r_60fps` | `true` | Hold `R` in Battle for native 60 FPS (2.0× speed) |
| `field_b_speed` | `true` | Hold `B` on Field for synced Player + Enemy speed boost at 30 FPS |
| `field_b_speed_percent` | `30` | Hold-`B` speed boost percentage (`1..200`; `30` = `+30%` / `1.297×`, `100` = exact `2.0×`) |
| `fast_loading_60fps` | `true` | 640 KB/tick async loading, 320 KB/tick split files & auto-60 FPS transitions |
| `fast_menus_and_fades` | `true` | 4× faster screen/blend fades, 1-frame sliding windows & 1-frame Camp/Shop fades |
| `enemy_draw_distance_multiplier` | `2.0` | Live enemy draw distance multiplier (`1.0..8.0`; `1.0` = vanilla/off; defeated respawn stays vanilla) |
| `english_banner_title` | `true` | English NDS/DSi home-menu banner title across all 6 language slots + valid Banner CRC16 |

On Windows, simply edit `patch_config.json` and run [`build.bat`](build.bat) (builds the ROM, emits `.xdelta`, and verifies everything; forwards `--config`/`-c` and `--no-xdelta` to `verify_rom.py`):

```bat
build.bat
```

Or invoke the Python CLI directly on any OS:

```bash
python -m patcher.build --config patch_config.json
```

Verify every binary invariant, hook, patch, and `.xdelta` round-trip SHA-256:

```bash
python scripts/verify_rom.py --config patch_config.json
```

## Documentation

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for the complete ARM9 / OV9 memory map, ITCM Entry 2 layout, state-machine analysis, and patch table.

## License

MIT License — see [LICENSE](LICENSE).
