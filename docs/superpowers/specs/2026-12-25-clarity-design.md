# Second round: clear to a first-time viewer, any mix of models, one command

**Why.** The first version looked great and was hard to follow. The demo showed ideas that had nothing to do
with the question, nothing said what each round was for, and nobody could tell which model version was playing.
The goal is a tool anyone who has used an AI model can pick up without being told how.

**Anti-goals.** Changing the look of the four rooms. More things on screen at once. Asking for API keys.

## Decisions

1. **Seats, not brands.** `AgentId` gains second and third seats per family (`claude-2`...). Two or three
   families: one seat each. One family: three seats, each given a different angle in round 1, because the same
   prompt three times returns the same idea three times. `--models claude=opus,claude=haiku` seats any mix.
   Runs where a family meets itself never count towards the leaderboard.
2. **Versions are shown and chosen.** Claude: the CLI's aliases. Gemini: `agy models`. GPT: the model list Codex
   caches. The version stands beside the name everywhere; Claude also reports the exact one it ran.
3. **The choice is remembered** in `~/.crucible/settings.json`; a CLI that is not installed starts switched off.
4. **Home, guide, four steps.** `warroom` opens a home screen: ask, demo, how it works, past debates. Asking is
   four steps, one thing at a time: your prompt, who debates, which room, check and send. The last step shows
   the exact text the models receive.
5. **The prompt is taken apart on screen.** After sending, the prompt splits into the ask, the musts and the
   must-nots, and flies to the models. One quick extra call returns how the first model read it, including what
   is unclear, so the viewer can correct it with `/`. The other models never see that reading.
6. **One place that says what is going on.** A strip across the top of every room: the five steps, and one plain
   sentence about this moment. Each round opens with a card saying what happens and what to watch for.
   `?` explains the screen, `space` freezes it, `i` brings the prompt back.
7. **The demo is one everyday question** with six ideas that answer it, and waits for Enter at each round.
8. **Logos from the real CLIs**, captured from their start screens: Claude Code's mascot, Antigravity's arch,
   Codex's `>_`.
9. **One command.** `warroom` from any folder (`war room` works too). Blueprints go to `~/warroom/`.

## Rejected

- Rebuilding the engine around free-form participants: every layer keys on `AgentId`; more members cost one enum.
- Letting the model's reading of the prompt replace the user's words: it would quietly change what was asked.
- Holding real runs at every round like the demo: they take minutes, and people walk away.
