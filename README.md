# SaGa 3: Champions of Time and Space — Shadow or Light (NDS) — QoL & Native 60 FPS Mod

A clean, pure Quality-of-Life (QoL) patch for **SaGa 3: Champions of Time and Space — Shadow or Light** on Nintendo DS (English Fan Translation **v2.0.830 Beta** by Cain & Easton West, Game ID `BZ3J`).

All patches are **100% pure QoL** — zero balance, combat math, encounter rate, aggro radius, or defeated-enemy respawn changes. Works on real Nintendo DS / DSi / 3DS hardware (flashcards & TWiLightMenu++) and emulators (melonDS, DeSmuME).

## Features

1. **Native 60 FPS Fast-Forward (2.0× Speed, 1× BGM, Exact Play-Time Clock)**
   - **Hold `R` in Battle** to double combat speed cleanly at native 60 FPS.
   - **Hold `B` on the Field** to run and explore at native 60 FPS (replaces the vanilla Field `B`-button slow-walk while keeping `B` = Cancel intact in menus, shops, battle, and dialogue).
   - **Automatic 60 FPS during Loading & Scene Transitions** — runs strictly during overlay/scene swaps and `Field ↔ Camp` init/fade/exit states, returning immediately to 30 FPS in active gameplay and menus.
   - Hardware-safe: guards Soft-Reset (`L + R + START + SELECT`) and DS Wireless (`IsWirelessActive`), never distorts BGM pitch, and preserves exact play-time clock counting.

2. **Instant Menus, Fades & Faster Loading Screens**
   - **4× faster screen fades** (`Fade::Start`, `Fade::StartIfDifferent`, `BlendFade::Start`).
   - **1-frame snappy menu window slides** (`CSlideWindow`, reduced from 4 frames to 1 frame).
   - **1-frame Camp & Shop transitions** (`CSceneCamp` fade-in/fade-out/submenu fades and `CSceneShop` fades reduced from 5 frames to 1 frame).
   - **64× higher async file loading budget** (10 KB/tick → 640 KB/tick) and **64× larger split-file chunks** (5 KB/tick → 320 KB/tick) for drastically shorter map & menu loading screens.

3. **2× Field Enemy Symbol Draw Distance (100% Vanilla Respawn & Aggro)**
   - Doubles the visible draw distance of live field enemy symbols (`400 → 800` units, and `2×` any map/script-configured distance, clamped safely to `0x7FFF`, preserving `-1` infinite draw distance).
   - Decoupled at read time so **defeated enemies (`state == 8`) keep their exact unmodified vanilla distance** — respawn rules, enemy aggro, and save files remain 100% vanilla.

## Quick Start (Applying the `.xdelta` Patch)

> **Note:** No copyrighted ROM files are included in this repository. You must supply your own clean ROM of **SaGa 3 - Champions of Time and Space - Shadow or Light (Japan) [T-En by Cain & Easton West v2.0.830 Beta]**.

Using **Delta Patcher** (GUI) or `xdelta3` (CLI):

```bash
xdelta3 -d -s "SaGa 3 (EN v2.0.830 Beta).nds" \
  patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta \
  "SaGa 3 (EN v2.0.830 + QoL 60fps).nds"
```

## Building from Source

Requires Python 3.10+ (stdlib only; `capstone` is optional for disassembly verification and `xdelta3` is optional for generating `.xdelta` patches).

```bash
python -m patcher.build \
  --input-rom "/path/to/SaGa 3 (EN v2.0.830 Beta).nds" \
  --output-rom "/path/to/SaGa 3 (EN v2.0.830 + QoL 60fps).nds" \
  --xdelta-out patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta
```

Verify every binary invariant, hook, patch, and `.xdelta` round-trip SHA-256:

```bash
python scripts/verify_rom.py \
  --clean-rom "/path/to/SaGa 3 (EN v2.0.830 Beta).nds" \
  --patched-rom "/path/to/SaGa 3 (EN v2.0.830 + QoL 60fps).nds" \
  --xdelta patches/SaGa3_EN_v2.0.830_QoL_60fps.xdelta
```

## Documentation

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for the complete ARM9 / OV9 memory map, ITCM Entry 2 layout, state-machine analysis, and patch table.

## License

MIT License — see [LICENSE](LICENSE).
