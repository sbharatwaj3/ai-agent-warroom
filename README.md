# CRUCIBLE

Ask one AI for ideas and you mostly get the safe ones, and it likes all of them. Here several AIs answer your question,
attack each other's ideas, give up the weak ones, repair the strong ones and vote. You are left with one idea that
survived and a plan to build it, and you can watch it all happen in your terminal.

![War room](docs/images/warroom.png)

## Start

**1. Install it.** You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python.

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/sbharatwaj3/ai-agent-warroom/main/install.ps1 | iex
```

macOS or Linux:

```
uv tool install git+https://github.com/sbharatwaj3/ai-agent-warroom && uv tool update-shell
```

**2. Open a new terminal and type**

```
warroom
```

in any folder. `war room` works too.

**3. Press `d` for the demo.** It is free, needs no AI, and explains itself step by step.

### Connect your AIs

It uses the command line tools of Claude, Gemini and GPT with the accounts you already have. There are no keys to paste.
**One is enough**; two or three are better.

| | Install | Sign in |
| --- | --- | --- |
| Claude | `npm install -g @anthropic-ai/claude-code` | `claude auth login` |
| Gemini | [Antigravity](https://antigravity.google) | `agy login` |
| GPT | `npm install -g @openai/codex` | `codex login` |

**My models** on the home screen shows which ones are ready and can ask each a tiny test question.

## Asking something

Four steps, one thing at a time: your prompt, who debates it, which room, check and send. The last step shows the exact
text the models will get.

![Who debates](docs/images/lineup.png)

You choose who takes part and which version of each. With only one, three copies of it debate each other, each told to
start from a different angle. Your choices are remembered.

Once you send it, your prompt is taken apart in front of you: what you want, what it must and must not be, and what is
still unclear. Press `/` to answer that, or to add a rule at any time.

![Your prompt, taken apart](docs/images/prompt.png)

## What happens

1. **Pitch.** Each model researches the question, throws away the obvious ideas and pitches two.
2. **Attack.** Each reads the ideas it did not write, with no names on them, and looks for the thing that already does it
   or the reason it cannot work.
3. **Kill one, fix one.** Each author has to give up one of its two ideas and repair the other.
4. **Vote.** They rank what is left. A vote for your own idea does not count.
5. **Blueprint.** The winner becomes a full plan. Then you find out whose idea it was.

The two lines at the top always say where you are and what is happening right now. `?` explains the screen, `space` freezes
it, `i` brings your prompt back.

**A real debate takes 10 to 20 minutes** and makes 11 to 17 long calls on your own plans, so it can use a noticeable part of
a five-hour limit. Lighter models and "standard" thinking use less.

## Rooms

The same debate in a different place. Press `m` to switch at any time; the room you start in also sets the rules.

| Room | What it changes | Good for |
| --- | --- | --- |
| War room | Originality and usefulness count the same | Anything |
| Tribunal | A judge checks every attack on a finalist (needs three seats) | Things that must really work |
| Colosseum | Hits are 40% harder, and an idea at zero has to die | Something original |
| Studio | A quiet page that rewards focus and usefulness | Small ideas, and reading |

| | |
| --- | --- |
| ![Tribunal](docs/images/tribunal.png) | ![Colosseum](docs/images/colosseum.png) |
| ![Studio](docs/images/studio.png) | ![The unmask](docs/images/unmask.png) |

## Afterwards

Every debate is saved in the folder `warroom` in your home folder:

- `CHAMPION_BLUEPRINT.md`: the winner, how the vote went, and the attack that improved it
- `BUILD_PROMPT.md`: paste it into a coding assistant
- `GRAVEYARD.md`: the ideas that died and exactly why, often the best read
- `TRANSCRIPT.json`: everything

**Past debates** on the home screen plays any of them again.

## What it comes up with

Real, unedited results.

| Question | Winner |
| --- | --- |
| A small desktop toy that makes someone who works alone feel accompanied | [Life Class](docs/examples/life-class/CHAMPION_BLUEPRINT.md), an unseen artist who draws your screen in pen while you work ([graveyard](docs/examples/life-class/GRAVEYARD.md)) |
| An evening at a small-town library that teenagers would choose over staying home | [Signed Blind](docs/examples/signed-blind/CHAMPION_BLUEPRINT.md), where a neighbour signs a promise to obey, leaves the room, and teenagers decide ([graveyard](docs/examples/signed-blind/GRAVEYARD.md)) |

## Without the menus

```
warroom run "A better way to share a car" --models claude=opus,gemini
warroom run "..." --models claude=opus,claude=sonnet,claude=haiku
warroom run "..." --mode tribunal --constraint "Under 100 euros" --kill "Apps"
warroom run "..." --headless          progress on stderr, the blueprint on stdout
warroom demo
warroom replay latest --speed 6
warroom history                       past debates and which model wins most
warroom doctor                        checks that every model answers
```

## Good to know

- The models get web search and nothing else: no shell, no file writes, none of your connected accounts. One gap: with web
  research off, Gemini is told not to search, but its CLI has no switch that enforces it.
- If a model fails, the others carry on, and the screen says so.
- Use a terminal of at least 100 by 30 characters with full colour; Windows Terminal is fine.
- Windows Smart App Control may refuse the small launcher uv creates. The installer notices and starts the program another way,
  so leave that setting alone.
- Set `TEXTUAL_ANIMATIONS=none` for a still picture.
- Developed and tested on Windows. macOS and Linux should work and have not been tried.
- The plans are written by language models. Check the claims that matter before you build on them.
- An independent project, not made or endorsed by Anthropic, Google or OpenAI. Names and marks belong to their owners.

## Working on it

```
git clone https://github.com/sbharatwaj3/ai-agent-warroom && cd ai-agent-warroom
uv run warroom
uv run pytest -n auto
uv run ruff check .
uv run python scripts/capture_views.py    every key screen as SVG and PNG, in captures/
```

`CLAUDE.md` holds the rules of the codebase, `docs/cli-flags-verified.md` what the three CLIs really do, and
`docs/design-direction.md` why it looks the way it does.
