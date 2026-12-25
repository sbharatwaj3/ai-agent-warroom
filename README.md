# CRUCIBLE

Give it a problem. Claude, Gemini and GPT each pitch two ideas, search the web to tear apart each other's, kill half of
them, rebuild the rest and vote blind. You get one idea with a blueprint you could start on tomorrow, and you can watch
the whole fight in your terminal.

![War room](docs/images/warroom.png)

## Start

You need [uv](https://docs.astral.sh/uv/) and at least two of the three CLIs, installed and logged in: `claude`, `agy`
(Antigravity) and `codex`. CRUCIBLE uses the logins you already have. It needs no API keys.

```
git clone https://github.com/sbharatwaj3/ai-agent-warroom
cd ai-agent-warroom
uv run crucible doctor
uv run crucible run
```

To have `crucible` everywhere: `uv tool install git+https://github.com/sbharatwaj3/ai-agent-warroom`. If Windows
Smart App Control blocks the small launcher that creates, leave the setting alone and use
`uv run python -m crucible` from the folder instead. The examples below assume `crucible` is on your path.

`crucible run` with no topic opens a brief builder. To skip it:

```
crucible run "Something that helps me pick up old side projects" --constraint "Buildable in four weeks" --kill "Notes apps" --mode tribunal
```

To see it without using any model quota, add `--mock`: a scripted demo of about a minute, always marked as one.

**A real run takes 15 to 20 minutes** and makes 13 to 16 long, web-searching model calls against your own subscriptions.
Use a terminal of at least 100x30 with truecolor; Windows Terminal is fine.

## What happens

1. **Blind pitches.** Each model researches the field, throws away the obvious ideas and pitches two.
2. **Red team.** Each gets the four ideas it did not write, with no names on them, and hunts for the thing that already
   does it or the reason it cannot work.
3. **Kill one, mutate one.** Each author must bury one of its own two ideas and rebuild the other without adding parts.
4. **Blind finals.** A strict ranking with no ties. A vote for your own idea does not count.
5. **Blueprint.** The winner is written up with its architecture, milestones, risks and the test that would kill it.
   Then the masks come off.

## Modes

Press `m` at any time to change how a run looks. The mode you start with also sets the rules.

| Mode | Rules | Look |
| --- | --- | --- |
| `warroom` | Balanced | Three models heat one pool of molten colour |
| `tribunal` | Every attack on a finalist is ruled on by the third model; technical depth weighs most | A courtroom, one idea on the stand |
| `colosseum` | Attacks do 1.4 times the damage, an idea at zero must die, originality weighs most | An arcade bracket |
| `studio` | Focus and usefulness weigh most | An edited manuscript, no motion |

| | |
| --- | --- |
| ![Tribunal](docs/images/tribunal.png) | ![Colosseum](docs/images/colosseum.png) |
| ![Studio](docs/images/studio.png) | ![The unmask](docs/images/unmask.png) |

## Having your say

Press `/` during a live run and type a rule, such as `It has to work offline`. Every model must obey it from the next
round and report how it did. Start with `!` to stop the current round and restart it with your rule at once.

## Afterwards

Each run is saved to `crucible_runs/<run id>/`:

- `CHAMPION_BLUEPRINT.md`: the winner, how the vote went and the critique that saved it
- `BUILD_PROMPT.md`: paste it into a coding agent
- `GRAVEYARD.md`: the dead ideas and exactly what killed them, often the best read
- `TRANSCRIPT.json`: everything

```
crucible replay latest --speed 6     watch it again as a short highlight reel
crucible history                     past runs and the all-time leaderboard
crucible export latest --out folder  write the files again
crucible run "topic" --headless      no interface: progress to stderr, blueprint to stdout
```

## What it comes up with

Real, unedited results. The graveyards are half the fun.

| Brief | Champion |
| --- | --- |
| A small desktop toy that makes someone who works alone feel accompanied | [Life Class](docs/examples/life-class/CHAMPION_BLUEPRINT.md), an unseen artist who draws your screen in pen while you work ([graveyard](docs/examples/life-class/GRAVEYARD.md)) |
| An evening at a small-town library that teenagers would choose over staying home | [Signed Blind](docs/examples/signed-blind/CHAMPION_BLUEPRINT.md), where a neighbour signs a promise to obey, leaves the room, and teenagers decide ([graveyard](docs/examples/signed-blind/GRAVEYARD.md)) |

## Good to know

- The models get web search and nothing else: no shell, no file writes, none of your connected accounts. One gap: with
  `--no-web`, Gemini is told not to search, but its CLI has no switch that enforces it.
- If a model fails, the other two carry on, and the screen says so.
- Choose models with `CRUCIBLE_CLAUDE_MODEL` (default `opus`), `CRUCIBLE_GEMINI_MODEL` and `CRUCIBLE_GPT_MODEL`.
- Set `TEXTUAL_ANIMATIONS=none` for a still interface.
- Blueprints come from language models. Check the claims that matter before you build on them.

## Working on it

```
uv sync
uv run pytest -n auto
uv run ruff check .
uv run python scripts/capture_views.py    every key screen as SVG and PNG, in captures/
```

`CLAUDE.md` holds the rules of the codebase, `docs/cli-flags-verified.md` what the three CLIs really do, and
`docs/design-direction.md` why it looks the way it does.
