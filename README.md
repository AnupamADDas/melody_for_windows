# Melody for Windows

A Windows desktop controller for OnePlus / OPPO earbuds that speak the HeyMelody protocol.

Verified end to end against a **OnePlus Nord Buds 3 Pro** (firmware 155/155/100).

## Screenshots

<table>
  <tr>
    <td align="center"><img src="screenshots/device.png" width="260" alt="Device page"><br>Device page</td>
    <td align="center"><img src="screenshots/noise-levels-sheet.png" width="260" alt="Noise cancellation level sheet"><br>Noise cancellation level</td>
    <td align="center"><img src="screenshots/equalizer.png" width="260" alt="Equalizer with BassWave"><br>Equalizer</td>
  </tr>
  <tr>
    <td align="center"><img src="screenshots/earbud-controls.png" width="260" alt="Earbud controls"><br>Earbud controls</td>
    <td align="center"><img src="screenshots/custom-eq.png" width="260" alt="Custom EQ editor"><br>Custom EQ editor</td>
    <td align="center"><img src="screenshots/dual-connection.png" width="260" alt="Dual connection"><br>Dual connection</td>
  </tr>
</table>

## The UI

The UI shows HeyMelody's device page in an Apple-style (iOS Settings) design. What appears and
in which order still comes from the decompiled app:
- **Look:** inset-grouped sections with uppercase headers and footers, iOS system colours for
  light and dark mode, Segoe UI Variable at optical sizes with size-specific tracking, large
  titles that hand over to a translucent, blurred navigation bar, and the app's own icons and
  English strings (both extracted from the APK).
- **Layout:** the same card order and display rules as `DetailMainRecyclerViewManager`.
- **Driven by the device:** which cards and rows appear is decided by the model's config entry, the
  earbuds' capability bitmap and the live feature switches. Each model shows only what it
  supports.
- **Live:** rows update in place from earbud events. The page structure rebuilds only when the
  set of available cards changes.
- **Theme:** follows Windows light/dark mode live.
- **Text:** every visible string is an original HeyMelody string resource; nothing is hard-coded.

| Page | Contents |
|---|---|
| My devices | Paired OnePlus/OPPO earbuds; opens the last one used and connects to it automatically when Windows connects. |
| Device page | Header with name, battery for case/L/R (charging bolt, low-battery bar) and product image. Noise control as a segmented control (click, or drag and flick the thumb); the ANC-level row opens the "Noise control mode" sheet (Auto/High/Moderate/Low, with the level Auto picked). Dual connection, spatial audio, equalizer, earbud controls, game mode, find my earbuds, more settings, firmware version and Disconnect. |
| Equalizer | Recommended presets, BassWave™ switch and slider, custom EQs, and **Add equalizer**. |
| Custom EQ editor | Per-band sliders; edits preview live on the earbuds. Save, rename or delete. |
| Earbud controls | Per-gesture, per-ear function pickers, limited to the options the model allows. The touch-and-hold noise cycle is a multi-select (at least 2 modes). Call controls are shown too. |
| Dual connection | On/off switch with the original restart warning, plus the list of known hosts and whether each is connected. |
| More settings | Auto play/pause (in-ear detection), Windows Swift Pair, the earbud fit test (Good/Average/Poor per ear) and power-saving mode, each shown only when supported. |
| Find my earbuds | Play/stop the tone, with the original in-ear warning. |

Also: a tray icon with battery level and quick noise-mode switching; Esc, the mouse back button
or a swipe from the left edge goes back.

**Window size** adapts to the screen. The first launch sizes a tall column from the usable area
of the screen it opens on (any resolution, scaling or orientation). After that, the size and
position you leave it at are remembered. Whenever the window moves to another monitor, or the
resolution, scaling or taskbar changes, it is re-fitted to stay fully on screen.

## Motion

All motion runs on springs (`gui/motion.py`: damping ratio + response, like SwiftUI), so every
animation can be interrupted and retargeted from where it is without a jump in velocity.
- **Navigation:** pushed pages slide in over the old one, which moves back 30% and dims. Going
  back during a push reverses the same motion. Dragging from the left edge pops the page 1:1
  with the pointer; on release the flick is projected forward to decide between finishing and
  cancelling, and the spring continues at the pointer's speed.
- **Sheets:** pickers open as card sheets. The page behind recedes (scaled, rounded, dimmed).
  Drag the grabber down to dismiss: the sheet follows the pointer, rubber-bands upward, and
  dismisses or snaps back depending on the projected landing point.
- **Alerts** scale from 1.15 to 1.0 while fading in; toasts drop in as a HUD capsule.
- **Controls:** switches, the segmented control and buttons react on press (stretch, shrink,
  highlight) and settle on springs.
- **Reduced motion:** when Windows "Animation effects" is off, slides and scales are skipped
  and state changes are instant.

## Rendering notes

- **No app-wide Qt stylesheet.** Labels take their font and colours from the palette. Cards,
  sheets and dividers paint themselves. Only buttons, sliders, the text field and scrollbars get
  a small per-widget stylesheet.
- **Frame clock:** springs advance once per display refresh. A background thread waits on
  `DwmFlush` (the next DWM composition, like CADisplayLink) and requests one frame from the UI
  thread. A Qt timer can't do this: Windows' 15.6 ms timer tick beats against a 60 Hz refresh
  and drops or doubles frames. A spring whose widget is deleted mid-animation is dropped from the
  clock instead of stalling the others.
- **Page transitions** move two cached snapshots on one layer (two blits per frame); measured
  frame gaps match the refresh interval (`tests/perf_probe.py`).
- **Separators** are exactly one physical pixel at any display scale (a 1px line at 125% would
  land on one or two pixel rows).
- **Navigation-bar blur** blurs only the strip under the bar, and only when the scroll position
  changes.
- **Sheets and dialogs** draw over a snapshot of the window, so live pages don't repaint during
  animations.
- **Device events** go only to the visible page. Rows update in place, and a page rebuilds only
  when its content signature changes.
- **Visibility:** never call `setVisible(True)` on a widget before it has a parent. Qt turns it
  into a top-level native window, which flickers on screen and is slow.

## Setup

```bat
cd windows-app
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python tools\extract_whitelist.py ..\HeyMelody_P_com.heytap.headset_V_v117.8.0-heymelody.apk
.venv\Scripts\python tools\extract_assets.py
run.bat
```

- `extract_whitelist.py` decrypts the model database bundled in the APK and writes
  `data/whitelist.json`, covering 85 OnePlus/OPPO models. It provides the per-model ANC/EQ
  indices, gesture options and feature flags. Without it the app still works, but with generic
  labels.
- `extract_assets.py` copies the original vector icons, the earbud placeholder image and the
  English strings from the decompiled resources into `assets/`. `gui/vector.py` renders the
  Android VectorDrawables through SVG.
- Both outputs are OPPO's material: keep them local and don't redistribute them.

## Building the installer

```powershell
winget install JRSoftware.InnoSetup          # once
.venv\Scripts\pip install pyinstaller        # once
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This produces two outputs:
- `dist\Melody\Melody.exe`, a one-folder PyInstaller build.
- `dist\MelodySetup-<version>.exe`, a per-user installer. It adds a Start-menu entry, an
  optional desktop icon and an optional "start with Windows" entry (that one launches into the
  tray), plus an uninstaller.

The version comes from `melody/__init__.py`. To smoke-test a build, run
`Melody.exe --selftest`. It loads the resources, scans Bluetooth, writes the results to
`%LOCALAPPDATA%\Melody\melody.log` and quits. The installer bundles `data/` and `assets/`, so
publish it only in a private repository.

## Usage

1. Pair and connect the earbuds in Windows Bluetooth settings.
2. Open the app, pick the earbuds and click **Connect**.
3. The phone's HeyMelody app can hold the control channel. If connecting fails, close it or turn
   off phone Bluetooth.
4. ANC changes need the buds **in your ears**. The firmware rejects or ignores them while the buds
   are in the case.

## Layout

```
melody/framing.py        link layer (0xAA | varint len | flag | 0 | [fsn] | data) + packet codec
melody/transport.py      WinRT RFCOMM socket, paired-device discovery
melody/link.py           request/response matching (cmd|0x8000 + seq), ACKs
melody/protocol.py       command ids, capability map, payload parsers/encoders
melody/notifications.py  device→host events (0x0204), pushes (0x05xx), device requests
melody/models.py         decrypted-whitelist lookup (ANC/EQ indices, gestures, features)
melody/device.py         high-level device: init sync, state, setters
gui/theme.py             iOS-style light/dark tokens, type scale, palette-based text styles,
                         follows Windows theme
gui/motion.py            springs, momentum projection, rubber-banding, velocity, reduced motion
gui/layout_rules.py      which cards/rows appear (port of DetailMainRecyclerViewManager)
gui/widgets.py           grouped sections, rows, switch, segmented control, nav bar, battery strip
gui/overlay.py           card sheets (drag to dismiss), alerts, toast (drawn over a window snapshot)
gui/pages/               home, detail, equalizer + custom EQ editor, controls, dual connection,
                         find, more settings, fit test
gui/main_window.py       navigation stack, spring transitions, edge swipe-back, tray, auto-connect
tests/ui_demo.py         drives the whole UI against a simulated Nord Buds 3 Pro (screenshots)
tests/ui_live.py         read-only UI walk-through against real earbuds
tests/perf_probe.py      page-build times and animation frame timing
tests/motion_test.py     interrupted push, swipe-back, sheet drag/flick, segmented control,
                         animations surviving a widget deleted mid-animation
tests/window_fit_test.py window fits screens from 1280x720 @125% to 4K and portrait
tools/raw_console.py     send raw commands:  raw_console.py <MAC> 0106 "010C 0101"
tools/live_check.py      dump everything the client reads from a device
tools/probe_devices.py   list paired devices + RFCOMM services
tests/test_offline.py    simulated earbuds; no hardware needed
```

## Protocol summary

- **Transport:** RFCOMM on the service UUID from the model config, usually
  `0000079A-D102-11E1-9B23-00025B00A5A5`, falling back to `00001107-…`. No pairing secret,
  challenge or encryption at the app layer.
- **Packet:** `[cmd u16 LE][seq u8][len u16 LE][payload]`. A response is `cmd|0x8000` with the same
  seq, and its `payload[0]` is the status (0 = OK).
- **Groups:**
  - `0x01xx`: GET
  - `0x02xx`: notifications. Events arrive as `0x0204 [eventId]…`.
  - `0x04xx`: SET
  - `0x05xx`: device pushes and requests, e.g. `0x0500` asks for UTC time.
- **Handshake:** `0x0100` returns a capability bitmap, which gates every other command. Then
  `0x0102 FFFF`, the GETs, and `0x0200` → `0x0205` for event registration.
- **ANC:** `0x0404 01 01 <1<<protocolIndex>`. Selecting a parent mode index makes the earbuds
  resume their last level.

Observed on hardware but not visible in the decompiled code:
- In Smart ANC, a GET for the current mode returns the *effective* level (for example Mild).
  The `0x0204/03` events report the logical mode (Smart = 7) and are repeated every ~3 s, so the
  client treats events as authoritative.
- `0x0406 <customId>` is ACKed but ignored for custom EQs. They have to be applied with
  `0x0418 02 …`, which sends the full band data.
- The feature-switch reply echoes the requested count and zero-pads unknown IDs.

## Limitations / not yet done

- Tested on one model only. Other models use the same code path and their own config entry, but
  are unverified.
- Verified on hardware (Nord Buds 3 Pro):
  - Noise modes and levels
  - Noise-cycle config (`0x0404 02 …`)
  - EQ presets
  - Custom EQ add, apply and delete (`0x0418` actions 1/2/3; the earbuds assign the id)
  - BassWave
  - Feature switches
  - Gestures
  - Fit test (`0x0405`, event `0x04`)
  - Dual-connection list
- Not verified on hardware: Find my earbuds (only the protocol is known to work) and the dual-connection on/off switch (turning it on or off restarts the earbuds).
- Not implemented: firmware updates, hearing tests, connecting/disconnecting individual
  dual-connection hosts (op codes unknown), renaming the earbuds, and product photos (the
  original downloads them from OPPO's cloud; a bundled placeholder is shown instead).
- Windows adaptation: phone-only items (AI translation, camera, account) are omitted. Where the
  phone app uses a phone-side spatial-audio path, the earbuds' own spatial-sound switch
  (feature 27) is shown instead.
- BLE-only devices (the GATT transport) aren't supported. Classic RFCOMM only.
- `data/whitelist.json` and `assets/` are derived from OPPO's APK. Keep them local; don't
  redistribute them.
