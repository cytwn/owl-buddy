# Owl Buddy (NightOwl for the desktop)

[繁體中文](README.md)

An owl that lives on your Windows desktop and keeps you company while you work with AI — not just Claude: it also appears when the ChatGPT/Codex desktop app, Antigravity, or an AI site in your browser (Gemini, ChatGPT…) is in front. It reminds you to stand up every hour and to go to bed, has timers and a Pomodoro mode, and can send your dictated message once you stop talking (Claude desktop app, ChatGPT desktop app and AI sites in your browser). The usage meter is Claude-only for now (5-hour and weekly).
Its look, menu and settings pages match the NightOwl Chrome extension exactly, but instead of living inside a browser tab it can fly anywhere on your screen.

> A personal project. Not affiliated with or endorsed by Anthropic.

## Download and install (no Python needed)

1. Download `OwlBuddy-Setup-1.0.0.exe` (about 81 MB) from the [Releases page](https://github.com/cytwn/owl-buddy/releases/latest). If your browser says the file is not commonly downloaded, choose "Keep".
2. Double-click it. The installer is not code-signed, so Windows may show a blue "Windows protected your PC" (SmartScreen) box: click "**More info**" → "**Run anyway**".
3. Follow the wizard. No administrator rights are needed; it installs for your account only. You can choose a desktop shortcut, starting with Windows, and launching right after setup.
4. The "Let the owl read your Claude usage" page shows exactly which line it adds to `~/.claude/settings.json`; the file is backed up first, and the line is removed when you uninstall. You can leave it unticked — the owl still works, it just won't show usage.
5. Start a new Claude conversation and the owl will begin showing your usage.

Requires Windows 10/11, 64-bit (tested on Windows 11 only). The settings page opens in Microsoft Edge, which comes with Windows.

**Check the download** (optional): open PowerShell in your Downloads folder and run `Get-FileHash .\OwlBuddy-Setup-1.0.0.exe`. The result must match this (PowerShell prints it in upper case, which is fine; the Release page also has a `.sha256` file):

```
5d9472e04bf29c56d2109b5d3ec3e885370a77c6afca396710b38cc0a9d7d80b
```

**Uninstall**: Windows Settings → Apps → Installed apps → "Owl Buddy" ("貓頭鷹小夥伴" if you installed it in Chinese). It removes the program, shortcuts and the start-with-Windows entry, and takes the added line back out of settings.json. It asks before deleting the owl's personal data (position, history, settings); the default is to keep it.

> The "Requirements" and "Install" sections below are for developers who want to run or change the source code. If you used the installer, you can skip them.

## Features

| Feature | What it does |
|---|---|
| Usage at a glance | Body colour = weekly usage (navy / orange / red); the small battery = 5-hour allowance left; hover for reset times |
| Mini dashboard | Hover the owl: per-platform usage, focus time today, breaks taken, bedtime, active timers |
| Break reminder | Flies a loop and hoots at your chosen interval; snooze for 10 minutes |
| Bedtime reminder | Flies to the centre of the screen at bedtime; limited snoozes; preview from settings |
| Timers | "In N minutes" or "at HH:MM", optional note, Pomodoro mode |
| Do not disturb / mute | DND = no sound, no flying, sleeping pose; mute = sound only |
| Screensaver | One click for a full-screen night scene (four scenes); press Esc to leave |
| Edge tuck | Leave the owl near the left/right screen edge for 2.5 s and it tucks away, half transparent; hover to bring it back |
| Auto-send after dictation | Press Caps Lock (or Fn+F9, or tap Right Ctrl) to dictate; after 3 s of silence it presses Enter for you. The Claude desktop app uses its own voice input; other AI apps (ChatGPT, Gemini on the web…) use Windows voice typing |
| Show over other apps | When off, the owl shows only while Claude, the ChatGPT/Codex desktop app, Antigravity, or an AI site in your browser (Gemini…) is in front — even if Claude is closed or minimized |
| Full settings page | 18 languages, bedtime (weekday/weekend), break interval, volume, size and appearance |

## Requirements

- Windows 10/11 (uses the Win32 API; Windows only for now)
- Python 3.13 (3.11+ should work; only 3.13 is tested)
- The Claude desktop app (Microsoft Store or regular installer). Usage data comes from a Claude Code mod (`mod/owl-usage-feed`).

### Packages

| Package | Required? | Used for |
|---|---|---|
| `PySide6-Essentials` 6.11.3 | yes | owl window, menu, reminder cards |
| `Pillow`, `numpy` | yes | images and sound |
| `sounddevice`, `opencc-python-reimplemented` | only for auto-send | microphone level, Simplified → Traditional Chinese |
| `PySide6-Addons` 6.11.3 (~200 MB) | **optional** | bundles a web engine; settings open in the owl's own frameless window |

**PySide6-Addons is optional. With or without it:**

| | Installed (option A) | Not installed (option B) |
|---|---|---|
| Popup, full settings, screensaver | open in the owl's own frameless window | open in Microsoft Edge app mode (same page and look, Edge's window frame) |
| Features | all | all |
| Needs | ~200 MB extra download | Microsoft Edge (built into Windows) |

- Nothing to configure: on every start the owl uses A if the package is installed and B otherwise. If it is installed but the web engine fails to open a window (e.g. a graphics-driver problem), it switches to B automatically and notes it in `owl.log`.
- Keep its version equal to `PySide6-Essentials`, and restart the owl after installing.
- If you use the Microsoft Store version of Claude, install it from **your own PowerShell window**, not from inside Claude: files written from inside Claude are redirected into Claude's private cache, where the owl cannot see them.

## Install

1. Put the whole folder in your work folder (**not** under `AppData`).
2. Dry run first — it only checks and lists what it would do:
   ```
   python install_owl.py
   ```
3. Then install for real:
   ```
   python install_owl.py --apply
   ```
   It installs missing packages, writes this machine's paths into the mod, creates Desktop and Startup shortcuts, and adds `CLAUDE_CODE_PLUGIN_DIRS` to the `env` of `~/.claude/settings.json` so new Claude sessions load the mod.
   Options: `--no-settings`, `--no-startup`, `--no-launch`.
4. Optional frameless settings window: `pip install PySide6-Addons==6.11.3`.

Start: double-click "貓頭鷹小夥伴" (Owl Buddy) on the Desktop. Quit: owl menu → close, or tray icon right-click → quit.

## Using it

- **Left click or right click**: open the menu.
- **Drag**: move it; the position is remembered.
- **Bottom-right handle**: drag to resize (72–260 px).
- **Three quick buttons**: screensaver (top right), mute (right), microphone (top left: auto-send after dictation; green = on, dark blue with a slash = off, click to toggle; hidden if the voice tool is not installed).
- **Tray icon**: left click opens the popup; right click to show the owl again, open settings, move it home, or quit.

## Auto-send after dictation

1. Click the microphone button at the owl's top left (or use the menu) to turn on "Auto-send after you finish speaking": the button turns green and a green microphone appears in the notification area.
2. Put the cursor in the text box you want to send from and press **Caps Lock** to start talking (Shift+Caps Lock still toggles caps).
3. Stop talking for 3 s: the tool ends voice input, waits for the text to land and presses Enter.
   While recording, Caps Lock again = send now; Esc = cancel (nothing is sent).

When you press Caps Lock, the tool looks at the foreground app and picks the voice input:

| | Claude's built-in voice input (Ctrl+D) | Windows voice typing (Win+H) |
|---|---|---|
| Works in | the Claude desktop app | other AI apps: the ChatGPT desktop app; ChatGPT, Gemini, Claude on the web, Copilot, Perplexity, DeepSeek, Grok… in a browser (Chrome, Edge, Firefox…) |
| How it is recognised | the app is the Claude desktop app | browsers: the address bar is read and must be one of these AI sites; ChatGPT desktop (Microsoft Store version): by program name |
| Needs | the Claude desktop app | an internet connection (Microsoft's online speech service) |
| Extra safeguards | — | Enter is pressed only if new text arrived in the box; nothing is pressed if you switched to another window |

- In the Claude desktop app everything works exactly as before.
- Before the first use of Windows voice typing, try **Win+H** in any text box yourself. Windows may show a "Microsoft speech services" notice or ask whether to contribute voice clips to improve recognition (optional; it works without).
- Windows voice typing stops by itself after about a minute without words. Win+H is a toggle, and pressing it after it stopped starts listening again, so at the end the tool presses it only if voice typing is still listening.
- Simplified Chinese is converted to Traditional (Taiwan); a missing full stop or question mark is added.
- Apps that are neither Claude nor an AI app (Notepad, Word…): nothing happens except a low beep; no keys are pressed.
- To try it on an AI website without sending: run `python voice_autosend.py --no-enter` in the `voice` folder (the Windows voice typing path places the text but does not press Enter; the Claude path is not affected).

## Data and privacy

- Everything stays on this computer: `%LOCALAPPDATA%\claude-owl\` (when started from the Microsoft Store Claude app: `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Local\claude-owl\`).
- The settings pages are served by a local HTTP server bound to `127.0.0.1` only, on a random port, with a random per-launch token and a strict Host-header check.
- The owl itself uses no external services and collects or uploads nothing. With Windows voice typing, Windows sends your speech to Microsoft's online speech service (that is how the built-in Windows feature works; it does not go through the owl).

## Known limitations

- Usage appears only after a Claude session has replied once; until then the battery shows "?".
- Only sessions inside the Claude desktop app are seen; a `claude` started from a plain terminal is not.
- ChatGPT Codex and Gemini have no desktop data source and show "waiting for sync".
- Auto-send needs a working microphone, and the cursor must be in the text box you want to send from.
- Windows voice typing needs an internet connection and recognises the current Windows input language.

## Tests

```
python -X utf8 tests/test_core.py
python -X utf8 tests/test_flight.py
python -X utf8 tests/test_settings.py
python -X utf8 tests/test_web.py
python -X utf8 tests/test_bridge.py
python -X utf8 tests/test_voice_targets.py
python -X utf8 tests/test_frozen.py
python -X utf8 tests/scene_smoke.py
```

## Building the installer (developers)

You need PyInstaller and [Inno Setup](https://jrsoftware.org/isinfo.php) 6.7 or later (install both from their official sources). The output folder must be empty:

```
python packaging/build_setup.py 1.0.0 <output folder>
```

This produces `OwlBuddy-Setup-1.0.0.exe` and a matching `.sha256`. The PySide6-Addons web engine is left out by default (add `--webengine` to bundle it; the installer grows from about 81 MB to about 198 MB); the settings page opens in Edge instead, with the same features.

## License and credits

- Code license: **MIT** (see `LICENSE`). The hoot sound is not covered by MIT; it stays under CC BY-SA 4.0 as described below.
- The hoot `assets/sounds/trial/A_clear_bright.wav` is edited from *Strix varia - Barred Owl XC457078.mp3* by Rob Porter (Wikimedia Commons / xeno-canto), licensed **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/). The edited file stays under CC BY-SA 4.0; see `assets/sounds/CREDITS.md`.
- The popup, settings and screensaver pages in `web/` come from the same author's NightOwl Chrome extension.
- The owl character art (`assets/owl/`, `web/assets/owl/`) and the screensaver night scenes (`web/assets/screensaver/`) were generated by the author (with AI image tools) and are released under the same MIT licence as the code: use, modify and redistribute freely, keeping the copyright notice in `LICENSE`.
