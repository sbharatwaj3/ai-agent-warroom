# Build Life Class

## Context

Life Class is a small Windows desktop toy for people who work alone. A 320×240 sheet of paper sits in the corner of the screen. On it, an unseen artist slowly draws the user's desktop in pen, lingering where the user works. When a window is dragged, the pen lifts, strikes the old drawing once and restarts. When the view changes, it waits in case the view returns. The feeling to protect is **patient attention**. It must never look like an edge filter being revealed.

## Hard constraints

- Runs from a standard Windows account. Use an `asInvoker` manifest, with no installer, service, driver or HKLM write.
- **No microphone or audio capture of any kind.** Do not reference any audio input API or package.
- No network code, keyboard hooks, AI models or telemetry.
- Release builds never write screen images, window titles or process names from a session to disk. The only process names stored are the user's exclusions.

## Stack

- C# on .NET 10 (LTS), WPF, x64, Windows 10 version 2004 or later. Publish as a self-contained folder in a zip.
- `Vortice.Direct3D11` and `Vortice.DXGI` 3.8.3 for DXGI Desktop Duplication. Do not use Windows.Graphics.Capture: it can put a border around the monitor.
- `OpenCvSharp4.Windows.Slim` 4.14.0.20261127. It omits contrib, so write Zhang-Suen thinning yourself.
- xUnit for tests.

## Files

```
src/LifeClass.Core/     Contours.cs Matching.cs Sitter.cs Attention.cs Hand.cs Sheet.cs Model.cs
src/LifeClass.Windows/  Eye.cs WindowWatch.cs GpuFallback.cs
src/LifeClass.App/      App.xaml Paper.xaml FirstRun.xaml app.manifest
tools/Replay/           runs Core on recorded frames; debug recorder
tests/LifeClass.Tests/
```

Core has no Windows calls. It takes frames, window records and a clock, and all randomness is seeded.

## Data model

```
Contour   { int id; Vec2[] pts; float length; float meanAngle; Kind kind(Edge|Hatch); nint hwnd; bool isChrome }
Stroke    { int id; int studyId; Vec2[] sourcePts; Vec2[] inkPts; float[] width;
            State state(Active|Obsolete|Cancelled); float progress; int groupId; DateTime at }
Strike    { int id; int studyId; int groupId; Vec2 a; Vec2 b; DateTime at }
Study     { int id; int cell; DateTime begun; TimeSpan drawn; Vec2 registration;
            int groupStrikes; Status status(Live|Waiting|Resting|Finished) }
WindowRec { nint hwnd; string process; RectF rect; int z; bool excluded }
```

Coordinates are in 480×270 study space. A page is 1600×1240 with 3×4 cells. Save to `Pictures\Life Class\yyyy-MM-dd.svg`, adding `-2` when twelve studies fill. The SVG is the only session store: put study, state, progress, source points and time in `data-*` attributes and reload them on restart. Write atomically every 60 s and on exit. Store exclusions in `%LOCALAPPDATA%\LifeClass\settings.json`.

## Capture

1. Using `IDXGIFactory1`, find the output containing the sheet. Create the D3D11 device on that output's adapter, then call `DuplicateOutput`.
2. Error handling:
   - `E_INVALIDARG`: re-enumerate, retry once.
   - `NOT_CURRENTLY_AVAILABLE`: rest, retry every 30 s.
   - Access denied, access lost or session disconnected: rest, recreate every 2 s.
   - `UNSUPPORTED` with several GPUs: write `GpuPreference=1;` to `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`, value name = full exe path, and relaunch once with `--gpu-retried`. If it still fails, tell the user to choose Power saving in Windows Graphics settings.
   - `UNSUPPORTED` otherwise: wait for a display change.
3. Correct rotation, downscale on the GPU to 480×270 with letterboxing, convert to grey.
4. Get window bounds with `DWMWA_EXTENDED_FRAME_BOUNDS`; skip cloaked windows. Paint excluded windows paper white before analysis. An unreadable process name counts as excluded.
5. Set `WDA_EXCLUDEFROMCAPTURE` on the sheet. If that fails, do not capture.

## Algorithm

**Glance** (at most 4 Hz, only on change): window rectangles, Sobel edges, matching. **Look** (before each stroke and after changes settle): full contours.

**Contours:** structure tensor σ 3; flow-guided difference of Gaussians with σc 1.0, σs 1.6, ρ 0.99, σm 3.0, two passes, threshold 0.5. Thin, trace and join across junctions under 35°. Split at corners over 70° and at 90 px. Simplify at 0.8 px and drop pieces under 12 px. In 12×12 cells, edge density above 0.25 with orientation coherence below 0.4 becomes a text block, drawn as 5 to 9 parallel hatch strokes. Keep all constants in one tunable record.

**Match:** at least 70% of points within 2 px of a current edge whose direction is within 25°. Two consecutive misses mean lost.

**Classify changes in this order:**

1. Window moved: same handle, new position, size within 2%.
2. Panned: phase correlation inside the foreground window, response above 0.3, and at least 60% of contours matching after the shift.
3. Lift the pen during either. After 2 s of stillness:
   - If the shift is under 24 px and all active strokes belong to the moved group, add it to `registration` and continue.
   - Otherwise mark the group obsolete, draw exactly one strike across its bounding box, mark it cancelled, look again and restart.
   - On the third such move in a study, start a new study instead of striking.
4. View lost: excluding moved groups, over 60% of active contour length is unmatched, with at least 5 active strokes. Hover for 20 s and keep partial progress. If the view returns, resume the interrupted stroke. If an earlier study has at least 65% of its length matched, reopen it. Otherwise start a new study. If more than four studies began in the last hour, wait 120 s instead of 20.
5. Scattered losses: one strike per stroke, at most three per minute; cancel the rest silently.

**Choose:** `0.40*attention + 0.35*length/90 + 0.25*exp(-distance/80)`. Pick from the top five, weighted by score, skipping contours covered by active strokes. Cancelled strokes never affect the score.

**Attention:** a 48×27 grid with a 90 s half-life. Feed it cursor movement, dirty regions under 5% of the screen and, weakly, the foreground window.

**Toolbars:** edges unchanged for 5 minutes while at least 40% of their window changed. Maximum ten strokes per study.

**Timing:** hover near the subject 3 to 5 s, draw at about 7.5 px/s, rest 1 to 3 s. Finish a study at 125 strokes. The first stroke starts within 3 s of Begin. Add low-frequency drift up to 0.8 px, tapered width and a 2 to 4 px overshoot on about one stroke in six.

## Interface

A borderless, opaque, always-on-top cream window that can be dragged and never takes focus while drawing. It shows the current study and a small nib. Click toggles the full page. Right-click offers **Rest**, **Leave blank…**, **Open folder** and **Close**. First run says that pictures are never saved, that only pen lines are, and that large headlines or photographs may stay recognisable; it lists running programs to exclude. Closing stops capture.

## Order of work

1. Capture and self-exclusion.
2. Debug recorder and replay tool.
3. Contours and animated ink.
4. Drag, pan and flip. **Stop here and show replays to the owner before continuing.**
5. Studies, reopening, toolbars and SVG reload.
6. First run, exclusions, failure messages and publishing.

## Acceptance tests

| Input | Expected |
|---|---|
| Synthetic window with 20 strokes moves 120 px left | 1 strike, 20 cancelled strokes, new stroke within 5 s of settling |
| Same window moves 10 px, all strokes in it | 0 strikes; registration is (−10, 0) |
| View flips mid-stroke at progress 0.4, returns after 8 s | 0 strikes; the same stroke id reaches 1.0 |
| View flips and stays | New study after 20 s; old strokes unchanged |
| View A, then B for 60 s, then A | Study A reopens; no third study |
| Edge vanishes, is struck, returns | A new active stroke; the cancelled one is untouched |
| Window moves three times | 2 strikes, then a new study |
| Excluded window showing black and white stripes | No contours inside it |
| Process killed after 5 minutes | Reload loses at most 60 s |
| Bright magenta test sheet over a grey desktop | No magenta in captured frames |
| Standard account | Runs with no elevation prompt |
| Scan of the app's own assemblies | No audio-input or network references |
| Eight-hour run | Under 3% of one core and 200 MB; report the measured values |

Report any test you could not run, especially the hybrid-GPU case, which needs real hardware. Before the program is shared, the owner must sign the executable and native DLLs, because Smart App Control blocks unknown unsigned code.

## Do not build

Faces, names, chat, moods, sound, colour styles, productivity statistics, a gallery, accounts, sharing, multi-monitor stitching or an automatic updater.
