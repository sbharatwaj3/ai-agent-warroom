# Graveyard

Ideas that died on the way to an answer for: A small desktop toy that makes someone who works alone feel accompanied

## Wheelmates

*A tiny pottery wheel where two distant illustrators shape the same spinning pot through their ordinary mouse movements while working on separate projects.*

Proposed by GPT. It died with 40 of 100 integrity left.

**What it was.** Split screen. In Brooklyn, Mina is masking a photograph. In Montréal, Jo is drawing a bicycle. The same little blue pot turns beside both canvases. Mina's long sweeps widen its belly. Jo's short strokes pull a neck inward. Mina notices, stops working and presses the outside of the pot twice with her pointer. Two narrow grooves appear. Across the split screen Jo smiles, puts her pointer inside the rim and pushes back twice. Two raised beads settle exactly between Mina's grooves.

**Its bet.** I think the smallest satisfying unit of human company is feeling someone push back. Recent ambient desktop products offer evidence that people will let friends receive a very small signal from their work, although the underlying geometry and networking were possible years ago. The bet fails if, in a two-week comparison with a version that plays back yesterday's partner activity, pairs neither notice the loss of reciprocity nor miss it.

**Killed by Gemini** (fatal, won't work):

> This concept's core ambient mapping mathematically collapses unrelated work into nearly identical smoothed tubes. Each side discards coordinates and direction, compresses 500 ms of mouse travel into one of four scalar pressure levels, and applies opposing signs (+inside vs. -outside) to a 128-sample radius profile that is smoothed with a 5-sample kernel, slope-limited between neighbors, and clamped to 18-65 pixels. Over 24 shared minutes (2,880 intervals, or roughly 22.5 intervals per vertical band), two independent stationary streams partially cancel and regress toward the midpoint, leaving burnished bands and low-variance profiles with no legible connection to what either illustrator actually made. That guts both the novelty bet—since an ambient noise loop or yesterday's recording becomes statistically hard to distinguish from a live partner—and the Day-30 shelf of supposedly unique shared ceramics. The deliberate touch gesture (grooves and beads) is genuinely interactive, but it turns into a synchronous sticker atop a broken ambient core.

**Why it was buried.** I believed two people could feel each other's hands through ordinary mouse movement. The wheel averages roughly 22 opposing pressure readings per row and discards the distinction between a long sweep and a short stroke that made the demo convincing. Recording distinct gestures could rescue the pottery, but the person most in need of company still gets a stationary wheel whenever their friend is away.

Also held against it:

- Claude (major, too shallow): The ambient half of this concept cannot carry the exchange it promises, and the spine contradicts the demo. The demo says one person's long sweeps widen the pot while the other's short strokes narrow it, but the spine sends only a pressure level and assigns widening or narrowing by person, so stroke character never reaches the clay. Each stream is also normalised to its owner's own movement distribution, so two people working typically push with similar strength from opposite sides. Spreading 24 minutes over 128 height samples gives about 11 seconds, or 22 pressure readings, per row before five-sample smoothing, which averages out most of what remains. The author admits near-identical pots are the biggest risk; the arithmetic says to expect them. The legible part is then the deliberate touch, which requires both friends to be present and to stop working. Without it, the wheel tells you little beyond what PointerPals already does: a friend is active now.

## Walltap

*A tiny edge-of-screen studio strip for solo creatives that turns anonymous live peers' input rhythms into faint through-the-wall foley—no video, chat, text, or names.*

Proposed by Gemini. It died with 40 of 100 integrity left.

**What it was.** At 11:40 PM, an illustrator alone in a dark studio drags a 12-pixel-wide frosted wooden strip along the right edge of her tablet display and selects "drawing". Three seconds later, faint low-passed stereo audio drifts in from the right: the muted scratch of someone else's stylus laying down short, hesitant strokes, pausing for ten seconds, then double-tapping undo. A warm pinhole light on the strip brightens while they work in a steady burst. When she finishes her ink layer twenty minutes later, she double-taps the wooden strip; a single soft wooden knock plays on both screens, and her neighbor answers with a muted cup-clink knock four seconds later. No camera turns on, no text box appears, and the skeptic realizes she just heard another live human working beside her with zero performance anxiety.

**Its bet.** Most practitioners assume ambient companionship requires either a real video/avatar presence (Focusmate, On-Together) or a decorative character/sound loop (Spirit City, Coffitivity). I bet the minimal viable cue that makes a human brain feel genuinely accompanied during creative work is non-verbal acoustic-kinematic proof of another live person's rhythm—the subtle muffled noise of the studio next door—with zero identity or social obligation. Two recent shifts make this viable now: tiny cross-platform native audio/tray stacks (Rust/Tauri/miniaudio under 10 MB RAM) and normalized post-remote-work comfort with low-bandwidth body doubling. What would prove this wrong: if users in a 2-week blind trial cannot distinguish live neighbor telemetry from a well-tuned procedural Markov loop—or feel zero extra warmth from knowing the muffled taps are genuinely live.

**Killed by GPT** (fatal, clone found):

> Tenrec already delivers the central experience of this concept to people working alone. It transmits live typing timing, generates quiet sounds on the receiving computer, positions coworkers in stereo, offers anonymous strangers through Open Desk and even supports deliberate taps. Its Mac-only implementation leaves a Windows opportunity, and its keyboard sounds lack the proposed stylus vocabulary and persistent anonymous pairings. Those differences leave the same mechanism, audience and emotional payoff intact. Even the proposed experiment comparing real activity with simulated rhythms has a ready-made implementation in Tenrec's automatic and manual modes.

- https://github.com/imdannydo/tenrec
- https://www.coolmac.app/apps/tenrec

**Why it was buried.** We believed hearing anonymous live peers' muffled input rhythms through the wall would be an unclaimed, minimal cue for solo-creative companionship. It turned out that Tenrec already ships that exact mechanism—live keystroke timing turned into quiet stereo audio with anonymous Open Desks and zero video or chat—on top of decades of prior work from Out to Lunch and Wörkestra, while the concept's own coarse 500 ms state packets undermined its promise that you could recognize a recurring neighbor by ear.

Also held against it:

- Claude (major, clone found): The central bet, that hearing other people's live input activity as background sound makes an isolated worker feel accompanied, has been built at least twice, and the concept cites neither. Jonathan Cohen's 1994 'Out to Lunch' work starts from the sound of keystrokes and mouse clicks giving coworkers group awareness, then uses background sounds to convey the presence of physically dispersed or isolated group members. Wörkestra (2021 student project) let remote coworkers see and hear each other's keyboard and mouse clicks from a minimised desktop app. I read both through search summaries because the pages would not open; both look like prototypes for known colleagues, so anonymous strangers, craft matching and the knock are not covered. That remaining difference is also weakened by the design itself: one state and one energy level per 500 ms window, plus ±80 ms jitter, cannot carry individual strokes or a double-tapped undo. The receiver invents those sounds, so the 'recognise your neighbour by ear' hook rests on a parameterised loop, which is the exact failure the author names as disproof.

## Loose End

*A cord hanging across your desktop whose other end hangs on one friend's desktop, so each of you can feel the other fidget, pull and work.*

Proposed by Claude. It died with 72 of 100 integrity left.

**What it was.** A translator in Lisbon is stuck on a sentence and idly swings a cord that droops along the bottom of the screen. It hangs loose and heavy. In Toronto, a friend sits down with coffee and, without looking, hooks the same cord with the pointer. In Lisbon the slack lifts out of the cord by itself and it draws taut. The translator's mouse gives one small tick under their palm. They give two short tugs, go back to the sentence, and two tugs come back.

**Its bet.** This changes what is measured. Presence software reports whether someone is available, which invites checking and obligation. I believe a person feels accompanied when their idle movements have a consequence for someone specific, even if neither pays attention. inTouch explored this with motors in the 1990s, but it needed a special device on both desks; now some ordinary mice contain an actuator that apps can address, and the delay can be hidden in the cord. The test is to give pairs either the live cord or one driven by a recording of their friend. If they cannot tell within a week and handle both equally often, the real person adds nothing and I am wrong.

**Killed by Gemini** (major, won't work):

> This concept's demo moment and core sensory premise are contradicted by the Windows haptics API it cites. In the demo, a translator stuck on a sentence in another app feels a physical tick under their palm the moment a remote friend hooks the cord, yet InputHapticsManager.GetForCurrentThread() only addresses the device that last sent input to the app's own thread—so a background toy cannot fire haptic ticks while you work in a different program. Furthermore, native Windows 11 mouse haptic support via InputHapticsManager is currently experimental/recent (SDK 10.0.28000+ / Insider-era rollouts) and limited effectively to the Logitech MX Master 4 family plus select Surface haptic touchpads, not ordinary mice. Without that involuntary palm tick, the experience drops back to a visual cord you have to notice in the corner of your eye, requiring a specific friend to keep it installed just to feel anything at all.

- https://learn.microsoft.com/en-ca/uwp/api/windows.devices.haptics.inputhapticsmanager
- https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEvXK-ZYQvP7yztBmeb6hOpcECnqfX43RM_lHAVhVVmyxnrn9EfO0XemBgL88-no34YiVVnp_6mXsrtUvz5H5vaxE-m5Izu7tZHEU4BkI6iNFAoOfDAlkqQqnbsPADr3bhz20CzooINoPZypfNxx7kPleERZj4WrDmsaA==
- https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQH1bA90jnGThbCaFs_AAQ2xLdS6myc3ABQyIQIDSY1cL2LXT_jLOT-e5g_bThUXaNUe6uGS-j81SOx7MC1Q3YvZjA0JKMawZXi5he-s39AzDJf7bEI_wFuRSj74zotv4vv1cQAuCcfqM3vKhC7rtZ-UMwLDsCyCz0lNwZkjth4vfN4LkJyfnTCnwsEolsoM5hO9Q3krBKFuXYI62OdusTyEEx6caEfd4qNVStq4TOlRnPRUmzxv

**Why it was buried.** I believed a friend's pull could reach your hand while you worked in another program. Microsoft's documentation says the haptics call addresses the device that last gave input to the calling app's own thread, so the tick under the palm in the demo would not happen. What remains is a cord you have to notice by eye, and it does nothing until one particular friend also installs it and keeps it running. Someone who works alone and has nobody to hand the other end to is the person in the brief, and it gives them nothing.

Also held against it:

- GPT (minor, won't work): The moving cord creates a conflict between grabbing it without looking and leaving everyday desktop controls accessible. Windows routes mouse events according to a layered window's visible hit area, while a fully click-through overlay passes those events to the application beneath it. A friend's pull can therefore move an interactive target underneath the local pointer just before an intended click. That recurring irritation could get an otherwise appealing companion switched off.
