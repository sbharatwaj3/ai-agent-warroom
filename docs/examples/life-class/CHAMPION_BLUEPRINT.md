# Life Class

*An unseen artist quietly draws your screen in pen while you work.*

People who work alone can already buy company: On-Together puts strangers' avatars in the corner of the screen. Those figures cannot respond to your work unless you show it to them. Life Class is a playing-card-sized sheet of paper on the Windows desktop where an unseen artist makes slow pen studies of your screen, lingering where you linger. It reads the monitor through a standard Windows interface, turns edges into pen strokes one at a time, and remembers which edge each stroke came from. When you drag a window, it lifts the pen, strikes the old drawing once and starts again. When you flip the canvas, it waits for you to flip back. It uses no AI model, network, microphone or admin rights, and it never stores a picture of your screen. The Windows features have existed for years; what is recent is visible demand, with On-Together's launch and demo reaching about 60,000 people by its studio's count. In a demo you would watch a pen trace the fox in your illustration, pause when you move it, and find you are holding still so it can finish the tail. The open question is whether live attention comforts people more than a pretty animation does. A two-week test answers it, and the plan says which result means stop.

## Why it won

Two of three judges placed it first and the third placed it second. It won because its company comes from attention to whatever you are doing now, in any Windows program, and because each day leaves a dated drawing you would miss. Its main rival, a marble run built from an Aseprite artist's undone drawings, was credited with safer engineering and, by one judge, a more surprising mechanism, but it served one program's users. Life Class had also repaired its capture method, its stroke tracking and its muddy all-day page when attacked.

The strongest doubt came from the judge who placed it second: its most persuasive moments depend on the artist holding still long enough to be observed, while the rival could surprise people working normally. This design reduces that dependence but does not remove it. Another judge found that dragging one window would have produced dozens of strike marks or a long stall, contradicting the concept's own demo. That is redesigned here and is the first thing to prove. Nobody has yet shown that the drawings look observed rather than edge-filtered.

## How the vote went

| Place | Finalist | By | Points |
| --- | --- | --- | --- |
| 1 | Life Class: A small sheet of paper on your desktop where an unseen artist draws your screen in pen, lingering where you linger, for people who work alone. | Claude | 3 |
| 2 | Offcuts: A desktop toy for Aseprite artists where an unseen workshop neighbour builds a working marble run from the drawings they undo. | GPT | 2 |
| 3 | Offprint: A tiny corner window for solo creatives that replays your own finished projects' abstracted messy moments—matched to your current struggle—as you work. | Gemini | 0 |

Decided by points from rivals. Votes for a model's own idea do not count.

- **Claude** ranked Life Class > Offcuts > Offprint. Life Class beats Offcuts because its company comes from attention to whatever you are doing now, in any program, and it leaves a dated drawing you would miss if it stopped. Offcuts has the more surprising mechanism and the safer engineering, but it serves only Aseprite users, and its neighbour is absorbed in a marble run rather than in the person working. Life Class also answered its critics well: it changed its capture method, gave every stroke a state, and split the day into separate studies. Offprint is last because blurred colour blocks and an undo graph are too faint to carry the reassurance it promises. It also treats a burst of undos as proof of struggle, when many artists undo constantly while working happily. Fix before building: Life Class handles a moved window badly. A single phase-correlation estimate assumes the whole frame shifted, but dragging one window moves only part of it. Every contour that moved then becomes obsolete, so dragging a half-drawn canvas could earn dozens of strike marks at roughly 14 seconds a stroke, or trip the 60% rule and make the pen wait 20 seconds. Either outcome contradicts the demo's single light strike and quick restart. Estimate motion per window or region, using window rectangles where possible, and treat a coherent move as one event: one strike for the group, then a restart in the new place. Before building the rest, test the drawings on recorded sessions of real panning, zooming and dragging, with someone who draws judging whether they look observed rather than edge-filtered.
- **Gemini** ranked Life Class > Offcuts > Offprint. Life Class beats Offcuts because it works beside any creative tool on Windows rather than living inside Aseprite alone, and its dated sheets of pen studies hold a lasting value after thirty days that a small workshop toy cannot match. Offcuts actually has the tighter engineering plan and an equally inventive core mechanic, so it is a close second, held back only by its single-app ceiling and narrower daily payoff. Offprint finishes last because a sixteen-by-ten blur of color blocks with an undo sparkline is too thin visually to carry genuine companionship for a month, and its reliance on Windows Graphics Capture leaves it exposed to the forced yellow recording border on unpackaged Windows 11 setups that Life Class already solved by switching backends. Fix before building: DXGI Desktop Duplication fails with DXGI_ERROR_UNSUPPORTED on hybrid-GPU Windows laptops when the capture process initializes Direct3D on the discrete GPU instead of the integrated adapter wired to the display. Before build, Life Class must explicitly enumerate DXGI adapters via IDXGIFactory1 and create its D3D11 device on the adapter that owns the target monitor output (with a graceful per-user fallback if the adapter cannot be matched).
- **GPT** ranked Offcuts > Life Class > Offprint. Offcuts wins because the neighbour has an independent purpose, and discovering what it did with yesterday’s rejected drawing gives the artist a reason to look back tomorrow. Life Class conveys attention beautifully, but its most persuasive moments depend on the artist holding still long enough to be observed. Offcuts can keep making surprising things while the artist works normally. Offprint comes last because frequent undoing is an unreliable sign of distress, and its abstract replay loses much of the personal detail that might make reassurance convincing. Fix before building: Offcuts still assumes that discarded pixels will regularly produce recognisable, mechanically useful pieces. A connected patch of twelve pixels can easily be an anonymous sliver. Prototype the extraction and physics pipeline against real editing sessions, measure how often recognisable scraps become working track, and tune selection and mounting rules before investing in the workshop animation.

## The critique that saved it

Gemini landed it (minor, gimmick):

> Even after fixing the capture border, a 900-stroke daily budget (~1 stroke every 32 seconds over an 8-hour workday) with a strict no-erase policy will quickly turn into a muddy pile of UI chrome and invalidated lines for real illustrators. In creative software, toolbars, layer stacks, color wheels, and menus occupy substantial static high-contrast edges at 480x270, while illustrators continuously zoom, pan, rotate, and flip the canvas horizontally while working. Every flip or zoom invalidates prior subject lines and triggers strike-throughs and redraws over old ink, so the Day-30 archive stops reading as an evocative record of changing artistic direction and becomes overlapping cross-hatching of panels and abandoned zoomed frames.

What changed because of the attacks:

- After GPT's attack (major, too shallow): Was: one score compared a screen raster with an ink raster, so strike marks counted as errors and a cancelled edge looked the same as a valid one. Is: the ink raster is gone. Each stroke is tied to its source contour and is active, obsolete or cancelled; an obsolete stroke gets exactly one strike mark outside the score, and new strokes are scored only against active ones, so a returning edge is drawn cleanly again.
- After Gemini's attack (major, won't work): Was: Windows.Graphics.Capture, whose coloured border can only be removed with a manifest capability and user consent, which Microsoft's documentation confirms. Is: DXGI Desktop Duplication in an ordinary per-user program, with the sheet still excluded from capture. The four-program default limit is stated, and the pen rests and retries if refused. The separate window-event hook was dropped because frame analysis now detects movement.
- After Gemini's attack (minor, gimmick): Was: one 900-stroke drawing of the whole screen, corrected all day. Is: up to twelve small studies on a sheet. A large view change makes the pen wait 20 seconds, then resume if the view returns or start a new study if it does not. Edges that stay fixed while the rest changes are treated as toolbars and capped at ten strokes. I did not wipe or restart the whole sheet at every zoom, because abandoned studies are the record worth keeping.

## Architecture

## 1. The core insight

Companion software keeps improving the figure you look at. Life Class bets that much of feeling accompanied is **being the subject of unhurried attention**, and that a pen which waits for you shows attention better than a face does.

Patrick Tresset's drawing robots are the nearest evidence. They look at a sitter, draw, pause and look again, and Tresset describes the sitter as an object of artistic attention. But the sitter must stop and pose. Here the subject is busy with something else.

Why now:

- Windows has long let an ordinary program read the desktop image, and since Windows 10 version 2004 a window can exclude itself from capture. The artist can therefore draw your screen without drawing its own paper.
- Demand is now visible. On-Together, a $9.99 coworking game released in January 2026, reached roughly 60,000 people across launch and demo, by its studio's count.

**The assumption carrying the most weight:** live attention, not slow drawing in general, is what comforts people. Section 8 tests it.

## 2. The first ten minutes

The user is an illustrator working on a fox in Clip Studio Paint.

1. **0:00.** They unzip `LifeClass` into a folder and run it. There is no installer or elevation prompt. A 320×240 cream sheet appears at the bottom right.
2. **0:05.** The sheet says: "I'll draw this screen. Pictures of it are never saved; only pen lines are. Tick anything I should leave blank." Running programs are listed, with known password managers already ticked. They tick their mail program and press **Begin**.
3. **0:15.** The text goes. A pen nib hovers, then draws the long curve of the fox's back at walking pace.
4. **2:00.** About eight strokes exist. The user has been working on the ear, so the pen moves there.
5. **3:00.** They drag the canvas window left. The pen stops mid-stroke and lifts. Two seconds after the window settles, one light line crosses the old drawing and the pen starts in the new place.
6. **5:00.** They flip the canvas. The pen hovers. They flip it back, and the pen finishes the interrupted ear from where it stopped.
7. **8:00.** They click the sheet. The view pulls back to the full page: one study under way and eleven empty places. Another click returns.
8. **10:00.** They close it. Capture stops, and `Pictures\Life Class\2027-01-11.svg` holds about 40 strokes.

The live view shows only the current study because twelve studies on a playing card would be illegible.

## 3. The hard part

**The problem is drawing a subject that keeps changing without producing mud, and without looking like an edge filter being revealed.**

The answer comes from life classes with a moving model: many short studies on one sheet, some abandoned. Four rules make it work.

**Every stroke remembers its source.** A stroke stores the contour it was drawn from and a state: `active`, `obsolete` or `cancelled`. Only active strokes influence what is drawn next, so an edge that returns is drawn cleanly again.

**Movement is one event, not many losses.** A single whole-screen shift estimate fails when one window is dragged, because only part of the image moves. Life Class first compares window rectangles, then estimates panning inside the window being worked in, and only then asks which contours vanished. A coherent move earns one strike mark for the whole group.

**A changed view earns patience.** After a flip, zoom or program change, the pen waits before starting a new study. If an earlier view returns, it goes back to that study.

**Looking is visible.** Before each stroke the nib hovers near its next subject for 3 to 5 seconds. Strokes follow the contour with slight drift and occasionally overshoot. This is what should separate it from a filter, and it needs tuning by someone who draws.

### Rejected approaches

- **Comparing the screen with an image of the ink.** This cannot tell a cancelled edge from a valid one, and it counts strike marks as errors.
- **Windows.Graphics.Capture.** It can draw a coloured border around the monitor, and removing that border needs packaging and user consent.
- **One continuous all-day drawing.** Zooms and flips would bury it.
- **An image model.** It would invent things. The appeal is that the pen saw what you did.

## 4. Components and data model

| Component | Owns |
|---|---|
| `Eye` | Desktop duplication, adapter choice, retry, 480×270 greyscale frame |
| `WindowWatch` | Visible window rectangles, process names, exclusions |
| `Attention` | A 48×27 map of where the user has been working |
| `Contours` | Edge extraction, tracing, text blocks, matching |
| `Sitter` | Classifies each change: still, moving, moved, view lost, view returned |
| `Hand` | Chooses the next stroke, timing, wobble, partial progress |
| `Sheet` | Studies, strokes, SVG reading and writing |
| `Paper` | The window: live study, full page, nib, first-run list |

```
Contour   { int id; Vec2[] pts; float length; float meanAngle;
            Kind kind /*Edge|Hatch*/; nint hwnd; bool isChrome }
Stroke    { int id; int studyId; Vec2[] sourcePts; Vec2[] inkPts;
            float[] width; State state /*Active|Obsolete|Cancelled*/;
            float progress /*0..1*/; int groupId; DateTime at }
Strike    { int id; int studyId; int groupId; Vec2 a; Vec2 b; DateTime at }
Study     { int id; int cell /*0..11*/; DateTime begun; TimeSpan drawn;
            Vec2 registration; int groupStrikes;
            Status status /*Live|Waiting|Resting|Finished*/ }
SheetFile { DateOnly date; int page; Study[]; Stroke[]; Strike[] }
WindowRec { nint hwnd; string process; RectF rect; int z; bool excluded }
MoveEvent { nint hwnd; Vec2 delta; int groupId; Source src /*Window|Pan*/ }
```

Points use the study's 480×270 space. The SVG is the only store. Each stroke is a `<path>` with `data-study`, `data-state`, `data-progress`, `data-src` and `data-at`, so a restart can reload the day. Window titles and process names are never written.

The page is 1600×1240 units: three columns by four rows of 480×270 cells, with margins. If twelve studies fill, the day continues in `2027-01-11-2.svg`.

## 5. Key algorithms

### Capture

1. Create an `IDXGIFactory1` and enumerate every adapter and output. Find the output containing the sheet and create the D3D11 device on **that output's adapter**. Microsoft requires this match.
2. Call `DuplicateOutput` and handle the result:

| Result | Action |
|---|---|
| `E_INVALIDARG` | Re-enumerate and retry once |
| `UNSUPPORTED` | On a multi-GPU machine, run the fallback below; otherwise wait for a display change |
| `NOT_CURRENTLY_AVAILABLE` | Four programs are already duplicating. Rest the pen, retry every 30 s |
| `E_ACCESSDENIED`, `ACCESS_LOST`, `SESSION_DISCONNECTED` | Rest the pen, recreate every 2 s |

3. **Hybrid laptop fallback.** Microsoft documents that duplication fails by design on the discrete GPU of a hybrid system. Enumeration alone may not fix it. Write `GpuPreference=1;` under `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`, named with the full program path, and relaunch once with `--gpu-retried`. This key is per user. Published guides agree on its format, but I found no Microsoft page confirming its effect on duplication, so test it on real hardware. If it fails, show: "I can't see this screen. In Windows Graphics settings, set Life Class to Power saving."
4. Correct rotated monitors, because Windows returns an unrotated surface. Shrink on the GPU to 480×270, letterboxing other shapes, and read back. Fill excluded windows with paper white before analysis. Treat an unreadable process name as excluded.
5. Call `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` on the sheet. If it fails, do not start capture.

### Two speeds

- **Glance**, at most 4 times a second and only when something changed: window rectangles, a cheap Sobel edge map, and contour matching.
- **Look**, once before each stroke and once after a change settles: full contour extraction.

This split is how the target of under 3% of one core should be reached. That figure is unmeasured.

### Contours

1. Smooth lightly. Compute the structure tensor (σ 3) and its tangent field.
2. Apply a flow-guided difference of Gaussians, after Kang, Lee and Chui: σc 1.0, σs 1.6, ρ 0.99, σm 3.0, two passes, threshold 0.5. These are starting values.
3. Thin to one pixel. Trace, joining across junctions when the turn is under 35°.
4. Split at corners over 70° and at 90 px. Simplify at 0.8 px. Drop anything under 12 px.
5. In 12×12 cells, edge density above 0.25 with orientation coherence below 0.4 means text or texture. Merge neighbouring cells and emit 5 to 9 parallel hatch strokes per block.

### Matching

Build a distance transform of the current edge map. A contour matches if at least 70% of its points lie within 2 px of an edge whose direction is within 25°. Two consecutive misses are needed before it counts as lost.

### Change classification, in this order

1. **Window moved.** The same window has a different position and its size is within 2%. While it moves, lift the pen.
2. **Panned.** Phase-correlate the interior of the active window. Accept a response above 0.3 if at least 60% of its contours match after the shift.
3. After either has been still for 2 s:
   - Shift under 24 px, everything drawn belongs to the moved group: absorb it into `registration` and keep drawing. Artists do this.
   - Otherwise, mark the group's strokes obsolete, draw **one** strike across their bounding box, mark them cancelled, look again and restart.
   - On a study's third such move, start a new study instead.
4. **View lost.** Excluding moved groups, more than 60% of active contour length has no match, with at least 5 active strokes. Hover for 20 s, preserving partial progress.
   - View returns: resume the interrupted stroke at `progress`.
   - An earlier study has at least 65% of its length matched: reopen it.
   - Otherwise: start a new study. If more than four began in the last hour, wait 120 s instead, so restless switching does not use up the page.
5. **Scattered losses.** Mark each stroke obsolete and give it one strike, at most three per minute. Later ones are cancelled silently.

### Choosing the next stroke

`score = 0.40·attention + 0.35·length/90 + 0.25·exp(−distance/80)`

Choose randomly among the top five, weighted by score, skipping contours already covered by an active stroke.

The attention map halves every 90 s. It gains from recent cursor movement, small changed regions and, weakly, the foreground window. It uses no keyboard hook.

Edges unchanged for five minutes while at least 40% of their window changed are toolbars, limited to ten strokes per study.

### Timing

Look for 3 to 5 s, draw at about 7.5 px/s, rest for 1 to 3 s. This averages about 14 s, so 125 strokes make a study of roughly 30 minutes. The first stroke starts within 3 s.

## 6. The thinnest version worth using

One monitor, one paper, one pen, drag and flip behaviour, program exclusions and the daily SVG.

| Left out | Reason |
|---|---|
| Colour, styles, pen choices | They turn attention into a filter menu |
| Name, face, messages | The artist must stay unseen |
| Sound | Nothing needs it, and it invites doubts about audio |
| Gallery or search | A dated folder already works |
| Statistics on time spent | That makes the artist a supervisor |
| Several monitors | It draws the one it sits on; move it to change subject |
| Sharing or accounts | Networking would undermine the privacy promise |

## 7. Milestones

**Week 1 decides whether to continue.**

- **Day 1: capture.** Save test frames in a debug build. *Check:* a non-admin account captures the desktop, the sheet is absent from every frame, and no border appears. Repeat on a hybrid laptop.
- **Day 2: recordings.** With consent, record six 20-minute sessions at 480×270: drawing, zooming, flipping, dragging, writing and layout. *Check:* a replay command yields identical frame counts twice.
- **Day 3: contours to ink.** *Check:* the fox recording gives a recognisable fox within 40 strokes.
- **Day 4: drag and flip.** *Check:* dragging a half-drawn canvas produces exactly one strike and restarts within 5 s of settling. Flip and return within 20 s produces no strike and finishes the same stroke.
- **Day 5: the eye test.** Show three people who draw six replays beside a plain version that reveals the same edges in scan order. *Check:* they call Life Class "observed" in at least 12 of 18 comparisons. If not, spend one more week on line and pacing. If it still fails, stop.

**Week 2: a full day.** Studies, returning views, toolbars and SVG reload. *Check:* an eight-hour run stays under 3% of one core and 200 MB. Killing it mid-study loses at most 60 s.

**Week 3: other people's machines.** First run, exclusions, failure messages and signing. *Check:* five people start it from a standard account without help.

**Weeks 4 and 5:** the test in section 8.

## 8. Risks and the test that would kill it

| Risk | Response |
|---|---|
| Smart App Control blocks unknown unsigned programs | Sign the program and its native libraries before sharing. Get the certificate early |
| Large headlines or photographs stay recognisable | Exclusions; say so on first run |
| Protected video captures as black | It becomes blank paper |
| Employers forbid screen capture | Aim at people using their own machines |
| It feels like surveillance | No statistics, no window names, instant close |

**The kill test.** Recruit 16 people who work alone. Each gets five working days with the live artist and five with the same artist drawing their screen **one hour late**, in random order. The late version queues contours in memory, never images. In both versions the pen rests for the first hour, so the start gives nothing away. Tell people that timing may vary, and explain fully afterwards.

Each evening, ask: "How accompanied did you feel while working today?" from 1 to 7. At the end, ask which week they would keep.

**Stop if** live averages less than 0.5 points above late **and** fewer than 11 of 16 choose live. If only one condition fails, run it again with new people. Sixteen people give a direction, not proof.

## 9. Critiques answered

- **A capture border around the monitor.** Solved by using desktop duplication.
- **Correcting a drawing was scored as damage.** Solved by stroke states; cancelled ink never affects choices.
- **An all-day page becomes mud.** Addressed with separate studies, toolbar limits and at most two group strikes per study. Real panning must confirm it.
- **Dragging a window triggers dozens of strikes or a stall.** Addressed by classifying movement before loss. This is the Day 4 check.
- **Hybrid laptops refuse capture.** Addressed by adapter matching and a per-user fallback. The fallback is unverified.
- **It only charms if you hold still.** Partly open. Small shifts are absorbed and interrupted strokes resume, but constant panning still yields fragments.
- **It may look like an edge filter.** Open until Day 5.

## 10. Prior art

- **[Paul, Patrick Tresset's robot](https://makezine.com/2016/07/20/artist-spends-a-decade-tweaking-robot-that-draws-beautifully-organic-portraits)** has better line and real physical presence, after about ten years of adjustment. Borrow the repeated looking, which the article reports is functional. The [2013 paper](https://research.gold.ac.uk/id/eprint/9255) covers its salient lines and visual feedback.
- **[On-Together](https://dailydot.com/on-together-coworking-game)** offers actual people. Borrow its modest place in the corner.
- **[Clip Studio Paint's timelapse](https://help.clip-studio.com/en-us/manual_en/210_file/Timelapse.htm)** is a faithful, exportable record. Borrow its willingness to resume.
- **[Coherent Line Drawing](https://umsl.edu/cmpsci/about/People/Faculty/HenryKang/coon.pdf)** draws cleaner still images. Borrow the edge method.

No idea was taken from the two runners-up.

## Sources

- https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/desktop-dup-api
- https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgioutput1-duplicateoutput
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity
- https://learn.microsoft.com/en-us/troubleshoot/windows-client/shell-experience/error-when-dda-capable-app-is-against-gpu
- https://www.freemancw.com/2020/11/desktop-duplication-on-hybrid-graphics-systems/
- https://www.ninjaone.com/blog/restore-gpu-preferences-for-apps-in-windows/
- https://learn.microsoft.com/en-us/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute
- https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/overview
- https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core
- https://www.nuget.org/packages/Vortice.Direct3D11/
- https://www.nuget.org/packages/OpenCvSharp4.Windows.Slim
- https://umsl.edu/cmpsci/about/People/Faculty/HenryKang/coon.pdf
- https://research.gold.ac.uk/id/eprint/9255
- https://webarchive.ars.electronica.art/festival/2014/c/en/5-robots-named-paul/
- https://makezine.com/2016/07/20/artist-spends-a-decade-tweaking-robot-that-draws-beautifully-organic-portraits
- https://dailydot.com/on-together-coworking-game
- https://help.clip-studio.com/en-us/manual_en/210_file/Timelapse.htm

## Directives honoured

You asked for:

- #1: It must run on Windows without admin rights
- #2: /!Nothing that listens to a microphone

How the blueprint answers:

- USER DIRECTIVE #1: Life Class ships as a self-contained zip that runs from a user folder with an asInvoker manifest and no installer, service, driver or HKLM write. Screen capture uses DXGI Desktop Duplication from an ordinary process, and the hybrid-laptop fallback writes only to the user's own registry hive. Running from a standard account is a Day 1 check and an acceptance test. One limit is not about admin rights: Smart App Control can block unknown unsigned programs, so the build must be signed before it is shared.
- USER DIRECTIVE #2: Nothing listens to a microphone. The artist responds only to screen content, window positions and cursor movement. The build prompt forbids any audio-input API or package, sound is left out entirely, and an acceptance test scans the app's own assemblies for audio-input references.

## About this run

- Topic: A small desktop toy that makes someone who works alone feel accompanied
- Domain: creative software
- Mode: warroom, web research on
- Debaters: Claude, Gemini, GPT
- Idea by Claude, blueprint by Claude
- Started 2026-12-24T21:39:26, took 9 min 55 s
- Run id: 20261224-213926_a-small-desktop-toy-that-makes-someone-who-works
