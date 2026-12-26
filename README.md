<div align="center">

# CRUCIBLE

### Claude, Gemini and GPT fight over your idea. The one that survives gets built.

An AI war room in your terminal. Ask a question, watch three rival AIs attack each other's answers<br>
until one is left, then let them build it, with every part tested by a model that wants it to fail.

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![No API keys](https://img.shields.io/badge/API_keys-none_needed-10B981)
![Models](https://img.shields.io/badge/models-Claude_·_Gemini_·_GPT-E08A63)
![Tests](https://img.shields.io/badge/tests-1%2C100%2B-06B6D4)

<img src="docs/images/hero.gif" alt="A debate from start to finish: the prompt is taken apart, the models research, attack each other's ideas, give up the weak ones and vote. The winner is unmasked, explained in plain words and built." width="100%">

[**Try it**](#try-it-in-one-minute) · [**How it works**](#how-a-debate-works) · [**It builds the winner**](#then-they-build-it) · [**Real results**](#what-came-out-of-it) · [**Ways to use it**](#seven-ways-to-use-it) · [**Questions**](#good-questions)

</div>

---

Ask one AI for ideas and you get the safe ones, and it likes all of them.

Here, every idea has enemies. Each model researches your question and pitches two ideas. Then they read each other's work with the names
removed, look for the product that already does it or the reason it cannot work, and **every author has to kill one of its own two ideas**.
What is left goes to a vote where nobody can win by voting for itself.

You get one idea that survived all of that, explained in words you can follow. Press `Enter` and they build it too.

## Try it in one minute

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python.

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/sbharatwaj3/ai-agent-warroom/main/install.ps1 | iex
```

**macOS or Linux**

```
uv tool install git+https://github.com/sbharatwaj3/ai-agent-warroom && uv tool update-shell
```

Open a new terminal, type **`warroom`** and press **`d`**.

The demo is free, needs no AI account and explains itself step by step. It plays a scripted debate, then really builds the winner: real files,
real git, real tests.

<details>
<summary><b>Connect your own AIs</b> (one is enough, two or three are better)</summary>

<br>

It drives the official command line tools with the plans you already pay for. There is no key to paste.

| | Install | Sign in |
| --- | --- | --- |
| Claude | `npm install -g @anthropic-ai/claude-code` | `claude auth login` |
| Gemini | [Antigravity](https://antigravity.google) | `agy login` |
| GPT | `npm install -g @openai/codex` | `codex login` |

**My models** on the home screen shows which are ready. With only one, three copies of it debate, each told to start from a different angle.

</details>

## How a debate works

| | Round | What happens |
| :---: | --- | --- |
| **1** | **Pitch** | Each model searches the web, throws away the obvious ideas and pitches two. They cannot see each other. |
| **2** | **Attack** | They read the ideas they did not write, with no names on them, and go for the weakest spot. Every hit costs health. |
| **3** | **Kill one, fix one** | Each author gives up one of its two ideas for good and rebuilds the other to survive the attacks. |
| **4** | **Vote** | They rank what is left, still blind. A vote for your own idea does not count. |
| **5** | **Blueprint** | The winner becomes a full plan. Only now do you find out whose idea it was. |

First, though, your prompt is taken apart in front of you, so you catch a misunderstanding before it costs you anything. Press `/` to answer
what is unclear, or to throw in a new rule at any moment.

![Your prompt, taken apart into what you want, what it must be, what it must not be and what is unclear](docs/images/prompt.png)

### The answer is written for you

A plan good enough to build from is hard to read. So a second model, one that did *not* write it, reads the plan and explains it: what it
is, what using it looks like, **which parts of your request it does not cover**, and the best reason it might fail.

![The result page in plain words](docs/images/result.png)

The full spec is one key away. `s` copies all of it with your prompt on top, ready for any other AI.

## Then they build it

If the winner is a program, `Enter` turns it into one. You see the plan first, and nothing is built until you say yes.

<img src="docs/images/siege.gif" alt="Building in the Colosseum: every part is a tower, and rivals fire on it with catapults" width="100%">

- **Everything at once.** The project is split into parts, and the models build them side by side, each in a git worktree of its own.
- **Proof or shut up.** Every part is attacked by a model that did not build it. **Opinions do not count:** an attack has to be a test, and
  it only counts if that test fails when *we* run it, twice.
- **No endless loops.** A broken part goes back at most twice, then a third model decides who is right. What still fails is kept for you,
  with the test that breaks it.
- **Duels.** Press `d` on a part and all three models build it, attack each other's versions, and the best one stays.
- **You keep the scars.** The result is an ordinary git repository, and every attack stays in it as a test.

| The plan, before you say yes | A duel over one part |
| :---: | :---: |
| ![The launch gate](docs/images/gate.png) | ![Three models build the same part and attack each other's version](docs/images/duel.png) |

It works in your own projects too. `warroom feat "export to CSV"` builds on a separate branch, and your files, your branch and your unsaved
work stay exactly as they are.

## Four rooms

The same debate in four different places, each with rules of its own. Press `m` to walk from one to the next, even in the middle of a fight.

| | The debate | The build |
| :---: | :---: | :---: |
| **War room**<br>Originality and usefulness count the same.<br>*Good for anything* | ![War room](docs/images/warroom.png) | ![A foundry: molten metal runs into moulds](docs/images/foundry.png) |
| **Tribunal**<br>A judge checks the attacks.<br>*For things that must really work* | ![Tribunal](docs/images/tribunal.png) | ![A cathedral: every part is a stained-glass window](docs/images/cathedral.png) |
| **Colosseum**<br>Hits are 40% harder, and an idea at zero has to die.<br>*For something wild* | ![Colosseum](docs/images/colosseum.png) | ![A siege: every part is a tower](docs/images/siege.gif) |
| **Studio**<br>Quiet, and rewards focus.<br>*For small ideas and for reading* | ![Studio](docs/images/studio.png) | ![A drawing board: ink, and a red pencil](docs/images/drawing-board.png) |

All of it is text. No images, no browser, just a terminal.

## What came out of it

Real runs, unedited.

**It invented** &nbsp; [*Life Class*](docs/examples/life-class/CHAMPION_BLUEPRINT.md), an unseen artist who draws your screen in pen while you
work, for "a small desktop toy that makes someone who works alone feel accompanied". The [ideas that died](docs/examples/life-class/GRAVEYARD.md) are the
best read.

**It planned** &nbsp; [*Signed Blind*](docs/examples/signed-blind/CHAMPION_BLUEPRINT.md), where a neighbour signs a promise to obey, leaves the room, and
teenagers decide, for "an evening at a small-town library that teenagers would choose over staying home".

**It built** &nbsp; [*Even Steven*](docs/examples/even-steven/README.md), which works out who owes whom after a trip, from
[a plan of 20 lines](docs/examples/even-steven/PLAN.md). Five parts and 132 tests in 14 minutes. On the way GPT broke it twice with real
failing tests, and both flaws were repaired.

```
Ana   paid  █████████████████████████████████████                  84.50
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░                    80.73
...
To settle up, 3 payments:
  Ben pays 3.77 to Ana.
  Ben pays 6.96 to Cleo.
  Dan pays 47.32 to Cleo.
```

## Seven ways to use it

1. **Find an idea.** For a program, a business, an event, a gift, a game. It does not have to be software.
2. **Rescue an idea you have.** Say what it is and what worries you, and ask for the version that works.
3. **From idea to program.** Debate it, read the winner, press `Enter`.
4. **Build a plan you already have.** `warroom build plan.md`
5. **Add something to your project.** `warroom feat "a dark theme" --repo path/to/project`
6. **Let it work overnight.** `warroom ship "a tool for ..." --auto-ship` does everything without asking.
7. **Settle which model is best**, for you. `warroom history` keeps the score of who wins.

**A better prompt gets a better fight.** Describe a problem and not a product: "my friends and I never agree on where to eat" beats "a restaurant
app". Say what you have already tried. Say what it must not be.

<details>
<summary><b>All commands</b></summary>

<br>

```
warroom                               the app, with everything in it
warroom demo                          the demo, straight away
warroom run "A better way to share a car" --models claude=opus,gemini
warroom run "..." --models claude=opus,claude=sonnet,claude=haiku
warroom run "..." --mode tribunal --constraint "Under 100 euros" --kill "Apps"
warroom run "..." --headless          progress on stderr, the blueprint on stdout
warroom ship "A tool for ..."         debate it, show the plan, build the winner
warroom build plan.md --duel parser   build a plan you have; every model builds the part named parser
warroom feat "Export to CSV"          something new in the project in this folder, on a branch of its own
warroom resume                        go on with a build that was stopped
warroom replay latest --speed 6       watch an old one again
warroom history                       past debates, and which model wins most
warroom doctor --write-check          checks that every model answers and can change files
```

</details>

## Good questions

<details>
<summary><b>What does it cost?</b></summary>

<br>

Nothing on top of the plans you have. But it does use them: a debate takes 10 to 20 minutes and 12 to 18 long calls, a noticeable part of a five-hour
limit. Lighter models and "standard" thinking use less. A build shows roughly how many calls it needs before you agree.

</details>

<details>
<summary><b>If I quit in the middle, do the models keep running and use up my limit?</b></summary>

<br>

No. The models run as programs that belong to the app, and they end with it. Tested with all three real models: a twentieth of a second after `q`, or after
the app was killed outright, none was left. What they had used up to that moment is used. Freezing the picture with `space` is different: it
stops only the picture.

</details>

<details>
<summary><b>What happens when a model reaches its limit?</b></summary>

<br>

In a debate the others carry on, and the screen says so. In a build the others take over its work. If all of them are out, the build waits
and goes on by itself, and `warroom resume` picks up one that you stopped.

</details>

<details>
<summary><b>What can the models touch on my computer?</b></summary>

<br>

In a debate they get web search and nothing else: no shell, no files, none of your connected accounts. One gap: with web research off, Gemini is
told not to search, but its tool has no switch that enforces it.

In a build they write code, and that code and its tests **run on your computer with your rights**, as with any coding assistant. What limits it:

- A model can only change files in its own copy of the project (Claude also has a scratch folder among the system's temporary files). If it touches a file
  outside its part, git tells us and it is undone.
- GPT and Gemini run commands in a sandbox without network. Claude can run nothing but the project's tests.
- Passwords and keys in environment variables are hidden from those tests.
- Only packages named in the plan you approved are installed, and only we use git, never a model.

</details>

<details>
<summary><b>Where do my results go?</b></summary>

<br>

Into the folder `warroom` in your home folder, and nowhere else:

- `CHAMPION_BLUEPRINT.md`: the winner in plain words, your prompt, and the full spec
- `BUILD_PROMPT.md`: paste it into any coding assistant
- `GRAVEYARD.md`: the ideas that died and exactly why
- `TRANSCRIPT.json`: everything

**Past debates** on the home screen plays any of them again, or takes you straight to the result.

</details>

<details>
<summary><b>Does it run on my machine?</b></summary>

<br>

It was developed and tested on Windows. macOS and Linux should work and have not been tried. It wants a terminal of at least 100 by 30
characters with full colour; Windows Terminal is fine. It builds Python and JavaScript projects. Rust and Go are recognised in a project of
yours, but that has not been tried.

If Windows Smart App Control refuses the small launcher, leave that setting alone: the installer notices and starts the program another way.
`TEXTUAL_ANIMATIONS=none` gives you a still picture.

</details>

<details>
<summary><b>Can I trust the winner?</b></summary>

<br>

More than a first answer, less than an expert. The plans are written by language models. Check the claims that matter before you build on them.

</details>

## Under the hood

One ordered stream of events feeds the screen, the history and the replay, and every picture is a pure function of the state and the time. That
is why you can switch rooms in the middle of an attack, and watch any old run again.

```
git clone https://github.com/sbharatwaj3/ai-agent-warroom && cd ai-agent-warroom
uv run warroom
uv run pytest -n auto
uv run ruff check .
uv run --with pillow python scripts/film.py      the pictures and films on this page
```

`CLAUDE.md` holds the rules of the codebase, [`docs/cli-flags-verified.md`](docs/cli-flags-verified.md) what the three tools really do, and
[`docs/design-direction.md`](docs/design-direction.md) why it looks the way it does. Built with [Textual](https://github.com/Textualize/textual).

---

<div align="center">
<sub>An independent project, not made or endorsed by Anthropic, Google or OpenAI. Names and marks belong to their owners.</sub>
</div>
