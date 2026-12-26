# CRUCIBLE

Ask one AI for ideas and you mostly get the safe ones, and it likes all of them. Here several AIs answer your question,
attack each other's ideas, give up the weak ones, repair the strong ones and vote. You are left with one idea that
survived and a plan to build it. And if you like, they build it too: several models at once, each part attacked by a rival
until it holds, while you watch it all happen in your terminal.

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

If the winner is a program, `Enter` has it built. See [From an idea to a program](#from-an-idea-to-a-program).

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

## From an idea to a program

![The foundry](docs/images/foundry.png)

1. **Plan.** One model splits the project into parts that can be built side by side.
2. **You decide.** You see every part, who builds it, what it has to prove, what would be installed and roughly how many calls it takes.
   Nothing is built before you say so. `d` turns a part into a duel, `/` adds a rule.
3. **Build and attack.** Every part is built in a copy of the project of its own. Then another model, never the one that built it,
   tries to break it. **Opinions do not count**: an attack has to be a test, and we run that test ourselves and see it fail, twice.
   A broken part goes back at most twice. Then a third model decides who is right. What still fails is kept for you, with the
   test that breaks it, and the rest goes on.
4. **Put together.** The parts are connected and the whole thing is attacked once more.
5. **Done.** You get a git repository, with every attack kept as a test.

A model may only change the files of its part; git tells us if it touched anything else, and that is undone. If a model reaches its limit, the
others take over, and if all of them have, the build waits and goes on by itself.

In a **duel** all models build the same part, attack each other's versions, and the best one stays.

![A duel](docs/images/duel.png)

There are three ways in, all under **Build something** or `Enter` after a debate:

| | |
| --- | --- |
| An idea that won a debate | A new project in a new folder |
| A plan you already have, as a text file | The same |
| Something new in a project of yours | A new branch, `crucible/<name>`. Your files, your branch and your unsaved work stay exactly as they are |

It builds Python and JavaScript projects. In a project of yours it uses the tests that are already there; Rust and Go are recognised too, but
that has not been tried.

Each room has a machine of its own for this:

| | |
| --- | --- |
| ![The cathedral](docs/images/cathedral.png) | ![The siege](docs/images/siege.png) |
| ![The drawing board](docs/images/drawing-board.png) | ![The launch gate](docs/images/gate.png) |

**What you should know before you say yes.** The program and its tests are written by models, and the tests run on your computer with your
rights, as with any coding assistant. While they work, the models can only change files in their own copy (Claude also has a
scratch folder among the system's temporary files). GPT and Gemini run commands in a sandbox without network; Claude can run nothing but
the project's tests. Passwords and keys in environment
variables are hidden from those tests. Only packages named in the plan you approved are installed.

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

And one that was built, from [a plan of 20 lines](docs/examples/even-steven/PLAN.md): [Even Steven](docs/examples/even-steven/README.md), which
works out who owes whom after a trip. Five parts, 132 tests, two real flaws found and repaired, in 14 minutes.

```
Ana   paid  █████████████████████████████████████                  84.50
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░                    80.73
...
To settle up, 3 payments:
  Ben pays 3.77 to Ana.
  Ben pays 6.96 to Cleo.
  Dan pays 47.32 to Cleo.
```

## Without the menus

```
warroom run "A better way to share a car" --models claude=opus,gemini
warroom run "..." --models claude=opus,claude=sonnet,claude=haiku
warroom run "..." --mode tribunal --constraint "Under 100 euros" --kill "Apps"
warroom run "..." --headless          progress on stderr, the blueprint on stdout
warroom demo
warroom ship "A tool for ..."         debate it, show the plan, build the winner
warroom ship "..." --auto-ship        the same without asking, for overnight
warroom build plan.md --duel parser   build a plan you have; every model builds the part named parser
warroom feat "Export to CSV"          something new in the project in this folder, on a branch of its own
warroom resume                        go on with a build that was stopped
warroom replay latest --speed 6
warroom history                       past debates and which model wins most
warroom doctor --write-check          checks that every model answers and can change files
```

## Good to know

- In a debate the models get web search and nothing else: no shell, no file writes, none of your connected accounts. One gap: with web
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
