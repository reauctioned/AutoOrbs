<div align="center">

<img src="./autoorbs/gui/static/orb-icon.png" alt="AutoOrbs" width="84" height="84" />

# AutoOrbs — Discord Quests Launcher & Orb Spoofer

**One-click Discord Quest spoofer and game activity launcher for Windows.**  
*Complete Discord Orb quests in a clean, Discord-native desktop UI — no 100GB game downloads, no terminal menus, no 99% timer stalls.*

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-111214?style=flat-square&logo=windows&logoColor=white)](https://github.com/reauctioned/AutoOrbs/raw/main/AutoOrbs.exe)
[![License](https://img.shields.io/badge/License-GPL%20v3-5865F2?style=flat-square)](./LICENSE)
[![Download](https://img.shields.io/badge/Download-AutoOrbs.exe-23A55A?style=flat-square)](https://github.com/reauctioned/AutoOrbs/raw/main/AutoOrbs.exe)

**Download here -> [AutoOrbs.exe](https://github.com/reauctioned/AutoOrbs/raw/main/AutoOrbs.exe)** *(Windows 10/11 64-bit, standalone `.exe`)*

</div>

---

## Why AutoOrbs?

AutoOrbs turns **Discord Quest** and **Discord Orbs** completion into a **zero-friction, one-click Windows desktop app** designed to look and feel like Discord's own Quests tab:

- **One-Click From Launch to Running:** Download [`AutoOrbs.exe`](./AutoOrbs.exe), double-click it, and hit **Run** on any game. No typing commands, no picking folders, and no manual `.exe` building.
- **16-Minute Smart Timer (Never Stuck at 99%):** Standard 15-minute timers frequently stop at 98–99% due to Discord's process-polling interval. AutoOrbs runs for **16 minutes** by default so quests reliably hit 100%.
- **New & Unlisted Quest Games Ready:** Includes curated support for newer Quest titles like **Petite Planet** (`Win64\petitplanet.exe`) and **Stranger Than Heaven** (`stranger than heaven.exe`) that older CLI tools didn't carry out of the box.
- **Discord Quests UI:** Native standalone desktop window (`WebView2`) with **Rich Cards** and **Compact Orb Grid** views, instant search across 25,800+ detectable games, Favorites, Recently Run, and a live Active Orbs bar.
- **Real Game Artwork & Local Cache:** Automatically fetches cover art via Steam Store, Discord RPC, and optional BYO SteamGridDB / IGDB keys, cached locally in `%LOCALAPPDATA%\AutoOrbs\thumbs\` with crisp Orb Tile fallbacks.
- **Clean Process & File Hygiene:** Runs minimal disposable stubs inside `%LOCALAPPDATA%\AutoOrbs\sessions\`, kills the full process tree on **Stop / Stop All**, and automatically reaps any orphaned files on startup.

---

## Screenshots

### Quest Launcher
![AutoOrbs Launcher](./docs/screenshots/launcher.jpg)

<details open>
<summary><b>Active Quest Tracking &amp; Advanced Drawer</b></summary>
<br/>
<table>
  <tr>
    <td align="center" width="38%">
      <img src="./docs/screenshots/active-quest.png" alt="Active Quest Card" width="100%" /><br/>
      <sub><b>Live Session Tracking</b> — PID, 16:00 timer, progress bar, and one-click Stop</sub>
    </td>
    <td align="center" width="62%">
      <img src="./docs/screenshots/advanced-drawer.png" alt="Advanced Drawer" width="100%" /><br/>
      <sub><b>Collapsible Advanced Drawer</b> — Exe Override, Manual Exe, Steam Quest Mode, and Diagnostics</sub>
    </td>
  </tr>
</table>
</details>

---

## Quick Start (For Users)

**Requirements:** Windows 10 or 11 (64-bit) + **Discord Desktop App** running. *(No Python installation required.)*

1. **Download here -> [AutoOrbs.exe](https://github.com/reauctioned/AutoOrbs/raw/main/AutoOrbs.exe)** (direct standalone download, or see [Releases](https://github.com/reauctioned/AutoOrbs/releases)).
2. **Launch** `AutoOrbs.exe` *(if Windows SmartScreen prompts, click **More info → Run anyway**)*.
3. **Prepare Discord:**
   - Accept your Quest inside Discord first.
   - Ensure **Discord → User Settings → Activity Privacy → "Share your detected activities with others"** is **ON**.
   - Verify the status pill in AutoOrbs shows **Discord Running**.
4. **Click `Run`** on your target game. Discord will detect it within 5–15 seconds and progress your Quest to 100%.
5. **Click `Stop` (or `Stop All`)** when finished — AutoOrbs terminates the stub process and cleans up its temporary files automatically.

---

## Advanced Features (Built-In, Out of the Way)

Click **Advanced** (or **Path** / **`•••`** on any card) only when you need extra control:
- **Exe / Path Override:** Switch between all detected `win32` executables for a game, save a custom relative path, or run a **Dry-Run** diagnostic.
- **Manual Exe:** Launch any custom executable name directly without searching the database.
- **Steam Quest Mode:** Generates a realistic `appmanifest_<appid>.acf` and scoped stub for Quests that verify Steam download state.
- **Preflight & Diagnostics:** Live check for Discord client processes, Steam installation, AppData paths, and orphan cleanup reports.
- **Settings & Storage:** Preferences, Favorites, timer duration, and optional BYO SteamGridDB / IGDB keys are saved cleanly in `%APPDATA%\AutoOrbs\config.json`.

---

## Running from Source (Developers)

```bash
git clone https://github.com/reauctioned/AutoOrbs.git
cd AutoOrbs
pip install -r requirements.txt
python autoorbs.py
```

- **Launch Desktop UI:** `python autoorbs.py` (or `python -m autoorbs`)
- **Legacy Terminal CLI:** `python autoorbs.py --cli`
- **Run Tests:** `python -m pytest -v`
- **Build Standalone `.exe`:** `python build.py` (outputs `dist\AutoOrbs.exe`)

---

## Legal Notice & Attribution

> **Educational purposes only.** This software is provided strictly to study how Discord's game detection works. Spoofing game activity may violate Discord's Terms of Service. Users are solely responsible for their own actions; use at your own risk.

- **License:** [GNU General Public License v3.0](./LICENSE)
- **Attribution:** Forked from [`strykey/orbshacker`](https://github.com/strykey/orbshacker). See [FORK_NOTES.md](./FORK_NOTES.md) for the architectural diff.
