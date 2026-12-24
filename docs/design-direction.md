# Design direction

## The idea

A crucible is a vessel you heat until only the metal is left. The interface takes that literally.

**The signature is the melt**: a live field of molten colour in half-block truecolor pixels at the centre of the
war room. The three models are its burners. Whoever is working pushes their own colour into it; attacks
make it spit; a killed concept sinks into it and is gone; the champion is poured out of it. It is the one
loud thing. Everything around it stays quiet, aligned and readable.

The person watching asks four questions, in this order. Every layout must answer them without hunting:

1. What is happening right now? (round, and who is doing what)
2. Which ideas are alive, and how hurt are they?
3. Why did that one just get hit? (the argument and its evidence, not only a tag)
4. How do I get a word in? (the whisper bar)

## Rules for all four modes

- Real content over chrome. If a pane would show a label and nothing else, it does not exist yet.
- One border weight, used only where two things would otherwise be confused. Prefer background tint and spacing. Never a box inside a box.
- Sentence case for everything except verdict stamps (`CLONE FOUND`, `SUSTAINED`), which are stamps.
- Colour has a job: amber is Claude, cyan is Gemini, emerald is GPT, crimson is damage, and nothing else may use them. State is never carried by colour alone.
- Text is cut at word boundaries with `…`, never mid-word and never wrapped into a neighbour.
- Only single-width glyphs: block elements, half blocks, braille, box drawing, geometric shapes, Greek. No emoji, no `⚡`.
- Contrast: body text at least 4.5:1 on its own background, dim text at least 3:1.
- 160x44 is the showcase; 100x30 must be complete, not squashed: drop secondary detail rather than shrink everything.
- The models never learn who wrote what. The UI does not name authors before the unmask and does not hint at them, but it does show live searches and attackers, so it must not claim that viewers cannot guess.
- `TEXTUAL_ANIMATIONS=none` gives a still, fully usable interface.

## Agents

Emblems are drawn on a half-block pixel grid (about 9x5 cells large, 5x3 small), each with its own motion so
they read apart in peripheral vision: Claude's sunburst **radiates** (rays pulse outward), Gemini's
four-point star **shimmers** (a highlight orbits), GPT's hex-knot **rotates** (a bright node travels round).
Idle emblems breathe slowly; working ones move; an errored one goes grey and still.

| Agent | Main | Light |
| --- | --- | --- |
| Claude | `#F59E0B` | `#FB923C` |
| Gemini | `#06B6D4` | `#38BDF8` |
| GPT | `#10B981` | `#34D399` |

## War room: the foundry table

Ground `#0D1017`, raised `#161B26`, text `#E6E9F0`, dim `#8A93A6`, hot `#FFD9A0`, damage `#F0435A`.

```
 crucible  <topic…>                                     round 2 of 5  Red team        04:12
 [rule chips, lit when they fire, decaying to a quiet outline]
  ✺ Claude          searching      ✦ Gemini      attacking      ⬡ GPT          thinking
    "terminal kanban…"               β has a clone                 reading github.com/…
  ┌ α Codename     ┐                                           ┌ δ Codename     ┐
  │ one-liner      │            . : the melt : .               │ …              │
  │ ███████░░░ 72  │        half-block plasma, beams           │                │
  ├ β …            ┤         arc over it to the cards          ├ ε …            ┤
  ├ γ …            ┤                                           ├ ζ …            ┤
  last hit: GPT on β, CLONE FOUND "argument in full…"  github.com/…
 scout ticker
 directives rail
 whisper bar
```

A beam leaves the attacker's pod as a bright head with a fading tail, arcs across the melt, strikes the card,
throws sparks, and the integrity bar drains rather than jumps. The latest hit's argument stays readable
beneath the table until the next one lands.

## Tribunal: one idea on the stand

Ground true black `#000000`, bone `#EDE6D6`, crimson `#B3123A`, burnished gold `#C9A227`. No melt.
Symmetry is the whole composition: the concept on the stand is centred with air around it; prosecutor's rail
left, cross-examiner's rail right, exhibits lettered (`Exhibit A  github.com/…`). A **balance scale** in
half-block pixels tilts with the running rulings. A ruling lands as a very large block-letter stamp,
SUSTAINED in crimson or OVERRULED in gold, that slams in, holds, and clears. A docket line shows who is next.

## Colosseum: the bracket

An arcade cabinet: deep indigo `#140A2E`, sun yellow `#FFD400`, hot pink `#FF2E88`, bone white, with crimson for
damage. The 6 → 3 → 1 tree fills the stage with heavy lines that light up as fighters advance.
Thick segmented health bars flash white, then deplete, then throw sparks. A kill gets a `K.O.` in giant pixel
letters; the loser's card breaks into falling glyphs and lands in the fallen pit along the bottom, where the
names pile up dim and struck through.

## Studio: proofs on paper

The only light mode: paper `#ECEAE4`, ink `#1E1C1A`, graphite `#6B665F`, one red pencil `#B8321F`. A real
typographic grid with a wide left margin, flush-left text and no boxes at all. Concepts are set like an
edited manuscript and the debate shows up as **proof marks**: a kill is a red strike-through with the reason
in the margin, a mutation is an underlined insertion, a hit is a margin tick. Agent colours darken for contrast
on paper. No beams, no particles, no movement except text arriving.

## The unmask

The run's one big moment, in the colours of whichever mode is active. In order: the champion's codename fills with
molten gold from the bottom up in large block letters and cools to its final colour; the origin emblem
resolves; the saving critic is named with the attack that did it; then everything settles into a calm reading
view of the blueprint. Any key skips to the end. The reading view is for reading: about 90 columns, real
headings, no motion.
