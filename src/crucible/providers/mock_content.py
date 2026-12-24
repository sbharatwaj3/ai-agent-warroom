"""The canned debate behind the mock provider: six concepts, twelve attacks, three voices.

Keyed by codename. Text that describes a concept never repeats its codename, because rounds 1 and 3
stream it before authorship is safe to reveal.
"""

from __future__ import annotations

from crucible.contracts import AgentId

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT

CONCEPTS: dict[str, dict] = {
    "Chesterton": {
        "author": C,
        "scores": (9, 8, 9, 9),
        "one_liner": "Point at a strange line of code and it runs the experiment of deleting it, then shows you exactly what breaks.",
        "demo_moment": "A developer two weeks into a job finds `sleep(0.3)` before a retry. They press one key. Forty seconds later a panel shows the line was added after a production incident, that removing it today makes two integration tests flake in 7 of 50 runs, and links the commit, the author's note and the failing trace side by side.",
        "why_existing_tools_fail": "git blame says who and when, never whether the reason still holds. Mutation testers delete code to grade the test suite, not to answer a question about one line. Chat assistants guess a plausible story from the diff and state it with the same confidence whether it is true or invented.",
        "cited_existing_tools": [
            "mutmut - https://github.com/boxed/mutmut",
            "git bisect - https://git-scm.com/docs/git-bisect",
            "git-of-theseus - https://github.com/erikbern/git-of-theseus",
            "difftastic - https://github.com/Wilfred/difftastic",
        ],
        "hard_technical_spine": "Track one syntax node, not one line, backwards through renames and reformatting with tree-sitter matching. At each ancestor commit that changed its meaning, rebuild a minimal environment in a throwaway worktree, delete or neutralise the node, and run only the tests whose coverage touches it, repeating runs to separate flakes from real failures.",
        "day_30_retention_hook": "Every answered question is saved beside the code as a short evidence note, so the second person to wonder about that line gets the answer instantly and the team builds a record of why its oddities exist.",
        "kill_list_compliance": "No chat box, no summary of the diff: every claim on screen is backed by a run or a commit you can open.",
        "novelty_bet": "People do not want an explanation of legacy code. They want permission to delete it, and only an experiment can grant that.",
        "kill_reason": "The experiment only answers when tests reach the line, and the lines people fear most are the ones nothing covers. Without evidence it would be one more tool that guesses.",
        "mutations": {
            G: "The answer now streams: history and the original commit appear in under two seconds, experiment results fill in underneath as runs finish, and the slow path is never a blank spinner.",
            P: "A line no test reaches is now reported as UNPROVEN, never as safe. The tool offers to record a characterisation test from a real run first and only then runs the deletion.",
        },
        "mutated_one_liner": "Point at a strange line of code: get its history in two seconds, then an honest verdict from actually deleting it (safe, breaks this, or unproven).",
        "strength": "it replaces a guess with a repeatable experiment",
        "flaw": "Repositories whose tests need live services will answer UNPROVEN too often; ship service stubbing or say so loudly on first run.",
        "audience": "Engineers inheriting a codebase older than their tenure in it.",
        "stack": "Python 3.12, tree-sitter, coverage.py contexts, git worktrees, SQLite, a Textual panel and an editor command",
        "modules": [
            ("tracker", "Follows one syntax node back through history, surviving moves, renames and reformatting."),
            ("selector", "Maps the node to the tests that execute it using per-test coverage contexts."),
            ("lab", "Creates a disposable worktree per experiment, neutralises the node, runs the selected tests repeatedly."),
            ("judge", "Turns run results into SAFE, BREAKS or UNPROVEN with a flake-aware confidence."),
            ("ledger", "Stores each verdict with its evidence next to the repository and re-checks it when the node changes."),
        ],
        "flow": "cursor -> tracker -> {history panel}\n                  \\-> selector -> lab (N worktrees) -> judge -> {verdict panel} -> ledger",
        "milestones": [
            "History of a single function across 500 commits, including two renames, in under two seconds.",
            "Coverage-context test selection on a real open-source repository.",
            "Deletion experiment with flake detection and an honest UNPROVEN path.",
            "Evidence ledger plus an editor keybinding.",
        ],
        "tests": [
            "A node that moved between files keeps one continuous history.",
            "A deliberately flaky test never produces a BREAKS verdict on its own.",
            "An uncovered line is reported UNPROVEN even when the suite passes without it.",
            "The user's working tree is byte-identical after any experiment, including a cancelled one.",
        ],
    },
    "Tripwire": {
        "author": C,
        "scores": (6, 7, 8, 6),
        "one_liner": "Learns the rules your code silently obeys and fails the pull request that is about to break one nobody wrote down.",
        "demo_moment": "A reviewer opens a green pull request. One extra check is red: 'In 1.2 million observed calls, `invoice.total` was never negative. This change makes it possible.' Under it sits a three-line input that proves it, generated while CI was still running the normal tests.",
        "why_existing_tools_fail": "Type checkers only know what someone declared. Property testing is superb but needs a human to think of the property first. Coverage says a line ran, never which assumption the lines after it were leaning on.",
        "cited_existing_tools": [
            "Daikon - https://plse.cs.washington.edu/daikon/",
            "Hypothesis - https://github.com/HypothesisWorks/hypothesis",
            "CrossHair - https://github.com/pschanely/CrossHair",
        ],
        "hard_technical_spine": "Sample argument and return values through sys.monitoring during the test suite, propose invariants from a fixed set of templates, discard any with a counterexample or too little support, then for each function touched by a diff search for an input that violates a surviving invariant and shrink it.",
        "day_30_retention_hook": "Each confirmed or rejected warning tunes which invariants matter, so the check gets quieter and sharper with every review.",
        "kill_list_compliance": "It is a CI check with a reproducing input, not an assistant and not a dashboard.",
        "novelty_bet": "The valuable specification already exists in runtime behaviour; nobody has to write it.",
        "kill_reason": "Invariant mining is thirty years of research with the same ending: hundreds of true but useless rules, and a team that mutes the check in week two.",
        "mutations": {
            G: "Only invariants that a diff can actually violate are ever shown, one per pull request, with the failing input first and the statistics hidden behind it.",
            P: "Candidates must survive both the test suite and a fuzzing budget before they may block anything; new ones only comment for two weeks.",
        },
        "mutated_one_liner": "One warning per pull request: an unwritten rule your change breaks, with the input that breaks it.",
        "strength": "its warnings arrive with an input you can run",
        "flaw": "False positives decide its fate; measure them on five real repositories before adding a single feature.",
        "audience": "Teams with a large dynamic-language service and reviewers who cannot hold it all in their heads.",
        "stack": "Python 3.12, sys.monitoring, Hypothesis strategies, a GitHub check",
        "modules": [
            ("probe", "Samples values at function boundaries with bounded overhead."),
            ("miner", "Proposes and falsifies template invariants."),
            ("hunter", "Searches for a diff-local violating input and shrinks it."),
            ("gate", "Posts one check with a reproduction and remembers the verdict."),
        ],
        "flow": "test run -> probe -> miner -> invariant store\npull request -> hunter(diff, store) -> gate",
        "milestones": [
            "Trace one real test suite with under 3x slowdown.",
            "Mine and falsify range, nullness and ordering invariants.",
            "Generate a violating input for a planted regression.",
            "Post the check and record reviewer feedback.",
        ],
        "tests": [
            "A planted sign flip is caught with a runnable input.",
            "An invariant with fewer than 100 observations is never shown.",
            "A rejected warning does not reappear on the next commit.",
        ],
    },
    "Pixel Alibi": {
        "author": G,
        "scores": (10, 8, 9, 8),
        "one_liner": "Click any pixel in your running sketch and see the line of code and the live values that painted it.",
        "demo_moment": "A generative artist is staring at one wrong orange streak in a field of 40,000 particles. They freeze the frame and click it. The editor jumps to line 88, shows `i = 31207`, `hue = 402`, and a scrubber rewinds that particle's last 200 frames as a glowing trail over the canvas.",
        "why_existing_tools_fail": "Browser devtools step through code, not through the picture: with forty thousand calls per frame you cannot find the one you care about. GPU frame debuggers speak in draw calls and buffers, not in the variables of a sketch. Creative coders debug by commenting things out until the artefact vanishes.",
        "cited_existing_tools": [
            "RenderDoc - https://renderdoc.org/",
            "Spector.js - https://github.com/BabylonJS/Spector.js",
            "p5.js - https://p5js.org/",
            "rr - https://rr-project.org/",
        ],
        "hard_technical_spine": "Instrument the sketch source so every canvas call carries a source span and a snapshot of the locals in scope. Record inputs, time and random seeds so any frame replays exactly. On click, re-render that frame into a hidden id buffer where each call paints a unique colour, read one pixel, and walk back to the span and values.",
        "day_30_retention_hook": "The scrubber becomes how the artist explores, not only how they debug: they rewind to the accidental frame they liked and fork the sketch from that exact state.",
        "kill_list_compliance": "No AI anywhere in the loop and no editor to switch to: it attaches to the sketch you already have.",
        "novelty_bet": "Debugging visual code should start from the thing you can see and arrive at the code, never the other way round.",
        "kill_reason": "Exact replay breaks on the first sketch that reads a webcam or a network socket, and an explorer that is sometimes wrong about which line drew a pixel is worse than none.",
        "mutations": {
            C: "Scope narrowed to 2D canvas sketches, where no GPU debugger reaches. The answer is source line and variable values, which pixel history in a frame debugger cannot give.",
            P: "Instrumentation is off until you freeze: only inputs, clock and seeds are recorded live, and the expensive snapshot happens during replay of the single frame you clicked.",
        },
        "mutated_one_liner": "Freeze your canvas sketch, click the pixel that looks wrong, and land on the line and the variable values that painted it, at full frame rate.",
        "strength": "the demo explains itself in one click and the replay spine is real engineering",
        "flaw": "Blended and anti-aliased pixels have several parents; show all of them, ranked by coverage, instead of picking one.",
        "audience": "Creative coders, data-art and game-jam developers working in 2D canvas.",
        "stack": "TypeScript, a Babel transform, OffscreenCanvas, a Vite plugin and a small overlay UI",
        "modules": [
            ("transform", "Rewrites sketch source so each drawing call carries its source span."),
            ("tape", "Records time, pointer, keys and random seeds per frame in a ring buffer."),
            ("replayer", "Reconstructs any recorded frame deterministically from the tape."),
            ("picker", "Renders the frame into an id buffer and resolves a pixel to the calls that covered it."),
            ("overlay", "Freeze, click, scrub and jump-to-source, drawn on top of the running sketch."),
        ],
        "flow": "sketch.js -> transform -> running canvas -> tape\nclick -> replayer(frame) -> picker(x, y) -> {span, locals} -> overlay",
        "milestones": [
            "Deterministic replay of a 10,000-particle sketch from its tape.",
            "Pixel-to-call picking with a correct answer under transforms and clipping.",
            "Local-variable capture for the clicked call only.",
            "Timeline scrubber and fork-from-frame.",
        ],
        "tests": [
            "A replayed frame is pixel-identical to the recorded one.",
            "Picking a pixel painted twice returns both calls, topmost first.",
            "With the tool idle, frame time is within five percent of the untouched sketch.",
            "A sketch using an unsupported input says so instead of replaying wrongly.",
        ],
    },
    "Foley": {
        "author": G,
        "scores": (8, 3, 4, 7),
        "one_liner": "Turns your service's live traces into sound so you hear a retry storm before any graph moves.",
        "demo_moment": "The room is quiet except for a soft, regular tick of healthy requests. Someone ships a bad config. The tick doubles, then stutters into a rattle with a low note under it, and three engineers look up before a single alert has fired.",
        "why_existing_tools_fail": "Dashboards need eyes on them and alerts need a threshold someone guessed in advance. Neither lets you keep half an ear on a system while you work on something else, the way a mechanic listens to an engine.",
        "cited_existing_tools": [
            "OpenTelemetry - https://opentelemetry.io/",
            "Sonic Pi - https://sonic-pi.net/",
            "py-spy - https://github.com/benfred/py-spy",
        ],
        "hard_technical_spine": "Consume a span stream, reduce it to rates and latency bands in short windows, and map each service to a voice whose pitch, density and dissonance follow those numbers, with a scheduler that stays steady when the input bursts.",
        "day_30_retention_hook": "Teams learn the sound of their own healthy system and notice deviations without trying.",
        "kill_list_compliance": "A single command that makes noise; no dashboard and no model.",
        "novelty_bet": "Hearing is a monitoring channel nobody is using.",
        "kill_reason": "It is delightful for one afternoon and muted by the second. Nothing it says cannot be said better by an alert, and open-plan offices do not allow it anyway.",
        "mutations": {
            C: "Silent by default: it plays only the thirty seconds before an alert, as a replayable clip attached to the incident.",
            P: "Each sound is backed by a named metric and a click that opens the exact traces behind it.",
        },
        "mutated_one_liner": "Attach to every incident a thirty-second sound clip of the system going wrong, linked to the traces behind each noise.",
        "strength": "it uses a channel no monitoring tool touches",
        "flaw": "Prove with a blind trial that listeners diagnose faster than with graphs, or it is decoration.",
        "audience": "On-call engineers who cannot watch a wall of graphs all day.",
        "stack": "Rust, an OTLP receiver, a small synthesiser",
        "modules": [
            ("intake", "Receives spans and aggregates them into short windows."),
            ("score", "Maps metrics to voices, pitch and rhythm."),
            ("synth", "Plays or renders the result without audible glitches."),
            ("clips", "Saves the window around an alert."),
        ],
        "flow": "OTLP -> intake -> score -> synth -> speaker | clip",
        "milestones": [
            "Steady audio from a replayed trace file.",
            "Distinct, recognisable sounds for errors, retries and slowness.",
            "Clip capture on alert webhook.",
        ],
        "tests": [
            "A ten-times burst changes density without dropping audio.",
            "The same trace file renders the same waveform.",
            "Silence means no data is announced, never mistaken for health.",
        ],
    },
    "Understudy": {
        "author": P,
        "scores": (7, 10, 9, 9),
        "one_liner": "Rehearses your database migration against yesterday's real query traffic and tells you which request would have stalled.",
        "demo_moment": "A pull request adds an index and renames a column. Ninety seconds later the check reports: 'The rename breaks 3 query shapes, 41,000 calls a day, all from the billing worker. The index build holds a lock long enough to queue checkout for 11 seconds.' Each line links to the exact statement.",
        "why_existing_tools_fail": "Linters read the migration file and warn about patterns, with no idea what your application actually asks the database. Staging has a hundred rows and no traffic. Online migration tools make a change safer to apply but do not tell you which caller it breaks.",
        "cited_existing_tools": [
            "squawk - https://github.com/sbdchd/squawk",
            "pgroll - https://github.com/xataio/pgroll",
            "Database Lab Engine - https://github.com/postgres-ai/database-lab-engine",
            "libpg_query - https://github.com/pganalyze/libpg_query",
        ],
        "hard_technical_spine": "Collect normalised statements and their frequencies, clone production into a copy-on-write branch, apply the migration while replaying a weighted, concurrent sample with generated parameters, and compare errors, lock waits and query plans with an unmigrated control branch.",
        "day_30_retention_hook": "It runs on every migration in CI, so the team stops scheduling schema changes for Sunday night.",
        "kill_list_compliance": "A CI check that produces numbers; no chat, no schema designer, no dashboard suite.",
        "novelty_bet": "The only honest test of a schema change is the traffic it will meet.",
        "kill_reason": "Faithful replay needs production-sized data and parameters nobody can safely copy, and the setup costs more than the outage it prevents for any team small enough to adopt it quickly.",
        "mutations": {
            C: "It now sits on top of thin-clone tooling and owns only the part nobody has: mapping each broken or slowed query shape back to the service and line that sends it.",
            G: "No production values ever leave the database: only normalised statement text and counts are collected, and parameters are synthesised from column statistics.",
        },
        "mutated_one_liner": "A CI check that replays your query shapes against the migrated schema and names the service, line and pause each change would cause, with no production data exported.",
        "strength": "it prevents a failure every team has already had, with numbers",
        "flaw": "Synthetic parameters can miss skewed data; report which shapes were replayed with low confidence.",
        "audience": "Backend teams on PostgreSQL who have been paged by their own migration.",
        "stack": "Python 3.12, pg_stat_statements, libpg_query, thin clones, asyncpg and a CI check",
        "modules": [
            ("collector", "Reads normalised statements and call counts from the server's own statistics."),
            ("synthesiser", "Builds plausible parameters from column statistics, never from rows."),
            ("stage", "Creates control and candidate clones and applies the migration to the candidate."),
            ("replayer", "Drives both with the same weighted concurrent load and samples lock waits."),
            ("report", "Attributes every regression to a query shape and, through code search, to a caller."),
        ],
        "flow": "pg_stat_statements -> collector -> synthesiser\nmigration -> stage(control, candidate) <- replayer -> report -> CI check",
        "milestones": [
            "Collect and classify statements from a sample application.",
            "Detect statements the new schema can no longer parse or plan.",
            "Measure lock queueing while the migration runs under load.",
            "Attribute findings to source lines and post the check.",
        ],
        "tests": [
            "A dropped column used by one query is reported with that query and its call rate.",
            "An index build without CONCURRENTLY shows a measured stall.",
            "No literal value from the source database appears in any artefact.",
            "The clones are destroyed after success, failure and cancellation.",
        ],
    },
    "Mergecut": {
        "author": P,
        "scores": (8, 6, 6, 5),
        "one_liner": "Branch, diff and three-way merge a video edit the way you do code.",
        "demo_moment": "Two editors cut the same scene overnight. In the morning one opens the merge view: both timelines side by side, forty clean changes already combined, and two real conflicts, each playing as a looping A/B preview to choose between.",
        "why_existing_tools_fail": "Editors share project files by locking them, copying them or renaming them final_v7. Binary project formats cannot be diffed by version control, and storing them in large-file extensions keeps every copy while explaining none of the differences.",
        "cited_existing_tools": [
            "OpenTimelineIO - https://github.com/AcademySoftwareFoundation/OpenTimelineIO",
            "Git LFS - https://git-lfs.com/",
            "difftastic - https://github.com/Wilfred/difftastic",
        ],
        "hard_technical_spine": "Convert timelines to a canonical tree of tracks and clips, match clips across versions by media and source range even after trims and moves, compute a structural three-way merge, and render conflicting regions from proxies.",
        "day_30_retention_hook": "Every delivered cut has a readable history, so 'go back to Tuesday's opening' takes one command.",
        "kill_list_compliance": "One job, merging timelines; no editor of its own and no asset manager.",
        "novelty_bet": "Editors are the largest group of people doing version control by filename.",
        "kill_reason": "Interchange export drops effects, colour and transitions, so a merged timeline comes back damaged. One lost grade and no editor opens it again.",
        "mutations": {
            C: "Merging is gone. It is now a review tool that shows what changed between two cuts and never writes a project file.",
            G: "One editing application, one round trip, verified: anything that cannot survive it is listed before you export.",
        },
        "mutated_one_liner": "See exactly what changed between two cuts of a video, played side by side, without touching the project file.",
        "strength": "it names a daily pain that version control ignores",
        "flaw": "Round-trip fidelity is the whole product; publish the list of what is lost before anyone merges.",
        "audience": "Small post-production teams sharing one timeline.",
        "stack": "Python, OpenTimelineIO, ffmpeg proxies, a local web viewer",
        "modules": [
            ("importer", "Normalises exported timelines."),
            ("matcher", "Pairs clips across versions."),
            ("merger", "Performs the three-way merge and lists conflicts."),
            ("viewer", "Plays differences side by side."),
        ],
        "flow": "export -> importer -> matcher -> merger -> viewer",
        "milestones": [
            "Round-trip a timeline and report every lost property.",
            "Readable diff of two cuts.",
            "Three-way merge with visual conflicts.",
        ],
        "tests": [
            "A moved and trimmed clip is one change, not a delete plus an add.",
            "Unsupported effects are listed, never silently dropped.",
        ],
    },
}

# (attacker, target) -> severity, tag, argument, fix, evidence, ruling, reasoning
ATTACKS: dict[tuple[AgentId, str], tuple[str, str, str, str, list[str], str, str]] = {
    (G, "Chesterton"): (
        "MAJOR", "GIMMICK_TRAP",
        "The demo hides the wait. On a real repository each historical experiment means installing that commit's dependencies, so 'press one key' becomes a ten minute build that nobody starts twice.",
        "Show history at once and let experiment results arrive underneath it.",
        ["https://git-scm.com/docs/git-bisect"], "SUSTAINED",
        "Rebuilding old commits is the slow part of bisection in practice, and the pitch gives no budget for it.",
    ),
    (P, "Chesterton"): (
        "FATAL", "FEASIBILITY_BREAK",
        "If no test executes the line, deleting it breaks nothing and the tool reports it safe. That is the common case for exactly the odd defensive code people ask about, so the headline feature can recommend an outage.",
        "Treat uncovered code as unproven and refuse to call it safe.",
        ["https://github.com/nedbat/coveragepy", "https://github.com/boxed/mutmut"], "SUSTAINED",
        "A passing suite says nothing about unexecuted code. The claim of safety does not follow.",
    ),
    (G, "Tripwire"): (
        "FATAL", "CLONE_FOUND",
        "This is Daikon with a CI badge. Likely-invariant detection from execution traces has existed since the late 1990s, and what it taught everyone is that the output is long, obvious and ignored.",
        "Surface only what a specific diff can violate, one finding at a time.",
        ["https://plse.cs.washington.edu/daikon/"], "OVERRULED",
        "The mining is prior work, but diff-local violation search with a shrunk input is not what the cited tool delivers.",
    ),
    (P, "Tripwire"): (
        "MAJOR", "FEASIBILITY_BREAK",
        "Test suites explore a sliver of the input space, so most mined rules are accidents of the fixtures. The first week is all false alarms.",
        "Require fuzzing to fail to break a rule before it can block a merge.",
        ["https://github.com/HypothesisWorks/hypothesis"], "SUSTAINED",
        "Support from tests alone cannot separate a real rule from a fixture habit.",
    ),
    (C, "Pixel Alibi"): (
        "MAJOR", "CLONE_FOUND",
        "Frame debuggers already answer 'what painted this pixel': RenderDoc's pixel history lists every draw that touched it, and Spector.js captures WebGL frames call by call.",
        "Own what they cannot do: source lines and variable values in ordinary 2D sketch code.",
        ["https://renderdoc.org/", "https://github.com/BabylonJS/Spector.js"], "OVERRULED",
        "Both exhibits stop at GPU calls. Neither maps a 2D canvas pixel to a sketch's source line and locals.",
    ),
    (P, "Pixel Alibi"): (
        "MAJOR", "FEASIBILITY_BREAK",
        "Snapshotting locals on forty thousand calls a frame will drop a sketch from 60 frames a second to a slideshow, and a timing-dependent sketch then draws something else.",
        "Record only inputs while running and capture values during replay.",
        ["https://rr-project.org/"], "SUSTAINED",
        "Capture at that rate is not free, and the pitch assumes it is.",
    ),
    (C, "Foley"): (
        "FATAL", "GIMMICK_TRAP",
        "It's a screensaver you can hear. No on-call engineer can act on a rattle: they will open the dashboard the sound was supposed to replace.",
        "Tie every sound to a named metric and the traces behind it.",
        [], "SUSTAINED",
        "The pitch names no decision the sound lets someone take that a threshold alert does not.",
    ),
    (P, "Foley"): (
        "MAJOR", "SHALLOW_SPINE",
        "Mapping a few rates to pitch and volume is a weekend with an OTLP receiver and Sonic Pi. Nothing here is hard enough to defend.",
        "Find the signal that is only audible, and prove it with a blind trial.",
        ["https://sonic-pi.net/"], "OVERRULED",
        "Stable, legible sonification under bursty input is harder than the attack allows, though not by much.",
    ),
    (C, "Understudy"): (
        "MAJOR", "CLONE_FOUND",
        "Thin clones for rehearsing migrations are exactly what Database Lab Engine sells, and squawk already flags the dangerous statements in CI. What is left is glue between two existing products.",
        "Own the attribution from a broken query back to the code that sends it.",
        ["https://github.com/postgres-ai/database-lab-engine", "https://github.com/sbdchd/squawk"],
        "OVERRULED",
        "The exhibits supply clones and static warnings. Neither replays observed query shapes and names the caller.",
    ),
    (G, "Understudy"): (
        "FATAL", "FEASIBILITY_BREAK",
        "Real traffic means real customer values. No security team lets a CI job copy production parameters around, so the replay has nothing to replay.",
        "Collect only normalised statements and synthesise parameters from statistics.",
        ["https://github.com/pganalyze/libpg_query"], "SUSTAINED",
        "As pitched, the collection step moves sensitive data into CI.",
    ),
    (C, "Mergecut"): (
        "FATAL", "FEASIBILITY_BREAK",
        "OpenTimelineIO is an interchange format for cuts, not a container for a finished edit: effects and grades do not reliably survive the round trip. A merge that returns a damaged project is data loss.",
        "Never write the project file until round-trip loss is measured and shown.",
        ["https://github.com/AcademySoftwareFoundation/OpenTimelineIO"], "SUSTAINED",
        "The exhibit itself describes editorial cut information, which confirms the gap.",
    ),
    (G, "Mergecut"): (
        "MAJOR", "SCOPE_BLOAT",
        "Diff, merge, proxy rendering, a conflict player and support for three editing suites is four products. The merge view alone will eat the year.",
        "Ship a read-only visual diff for one editor first.",
        [], "SUSTAINED",
        "Each listed part is substantial and the pitch sequences none of them.",
    ),
}

THOUGHTS: dict[AgentId, dict[str, list[str]]] = {
    C: {
        "DivergeResponse": [
            "Before proposing anything I want to know what already exists, because the obvious ideas here are all taken.",
            "Most tools in this space explain. Very few of them test what they claim, and that gap is where I would look: a claim the user can re-run is worth ten paragraphs of confident prose.",
            "Discarding the assistant-shaped ideas. They fail the kill list.",
            "I need a mechanism that stays useful when the model is removed entirely.",
        ],
        "RedTeamResponse": [
            "Reading each pitch for the sentence it would rather I did not check.",
            "Checking whether the cited tools really fall short in the way claimed. One of these comparisons is doing a lot of work and I doubt the source supports it.",
            "An attack without a fix is noise. Writing both.",
        ],
        "MutateKillResponse": [
            "Keeping the one whose central claim survives its worst attack, even if the other demos better.",
            "One objection here is simply correct. The design has to change, not the wording.",
        ],
        "CrossExamResponse": ["Ruling on evidence, not on eloquence.", "Opening the exhibit before I believe it."],
        "FinalsVoteResponse": ["Scoring the spine first, then asking which one I would still use in a month."],
        "ChampionSynthesisResponse": [
            "The objections that were sustained become requirements, not footnotes.",
            "Writing the build order so the riskiest claim is tested in week one.",
        ],
    },
    G: {
        "DivergeResponse": [
            "Start from the demo. What would make someone lean over and say 'do that again'?",
            "Text tools are crowded. Seeing and hearing are wide open: developers keep squinting at logs to understand things that are fundamentally visual, rhythmic or spatial.",
            "No chat windows. No dashboards.",
            "If the magic needs a paragraph of setup, it is not magic.",
        ],
        "RedTeamResponse": [
            "Playing each demo in my head with a slow laptop and a messy repository.",
            "Which of these is exciting on day one and uninstalled on day nine? I think at least one of them is a toy wearing a serious jacket, and I want to say why precisely.",
            "Hunting for the clone.",
        ],
        "MutateKillResponse": [
            "Cut the charming one if it cannot earn its place. Keep the one that changes how someone works.",
            "The attack stings because it is right. Making the fix part of the experience.",
        ],
        "CrossExamResponse": ["Does the evidence show the thing, or only something near it?"],
        "FinalsVoteResponse": ["Which one would I show a friend tonight?"],
        "ChampionSynthesisResponse": [
            "The first sixty seconds are the product. Designing outward from them.",
            "Keeping the surface tiny so the engine underneath can be excellent.",
        ],
    },
    P: {
        "DivergeResponse": [
            "Listing failures that cost teams real hours, then filtering for ones with a deterministic solution.",
            "A good candidate has a clear input, a checkable output and a place in an existing workflow such as CI. Anything that needs a new daily habit starts at a disadvantage.",
            "Estimating build cost per idea.",
            "Rejecting three ideas with no measurable success criterion.",
        ],
        "RedTeamResponse": [
            "Testing each claim against its failure path, not its happy path.",
            "For every pitch: what is the input when the data is dirty, the permissions are missing or the run is cancelled halfway? Two of these have no answer at all.",
            "Recording severity honestly.",
        ],
        "MutateKillResponse": [
            "Comparing remaining risk after the strongest fix, per concept.",
            "Narrowing scope until every milestone has a pass or fail test.",
        ],
        "CrossExamResponse": ["Sustained means the design as written cannot meet its own claim."],
        "FinalsVoteResponse": ["Weighting what a team would actually adopt inside a quarter."],
        "ChampionSynthesisResponse": [
            "Turning the debate into interfaces, milestones and acceptance tests.",
            "Every sustained objection gets a test that would fail if it returned.",
        ],
    },
}

SEARCHES: dict[AgentId, dict[str, list[tuple[str, str]]]] = {
    C: {
        "DivergeResponse": [
            ("search", "why was this line added tool git history experiment"),
            ("search", "mutation testing explain single line of code"),
            ("fetch", "https://github.com/boxed/mutmut"),
            ("search", "runtime invariant detection pull request check"),
            ("fetch", "https://plse.cs.washington.edu/daikon/"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://renderdoc.org/"),
            ("search", "database migration rehearsal thin clone CI"),
            ("fetch", "https://github.com/postgres-ai/database-lab-engine"),
            ("search", "OpenTimelineIO round trip effects lost"),
        ],
        "MutateKillResponse": [("search", "detect flaky tests repeated runs heuristic")],
        "CrossExamResponse": [("fetch", "https://github.com/nedbat/coveragepy")],
        "FinalsVoteResponse": [("search", "coverage contexts which test ran this line")],
        "ChampionSynthesisResponse": [
            ("search", "deterministic replay canvas animation record inputs seed"),
            ("fetch", "https://github.com/tree-sitter/tree-sitter"),
        ],
    },
    G: {
        "DivergeResponse": [
            ("search", "click pixel find code that drew it creative coding"),
            ("fetch", "https://p5js.org/"),
            ("search", "sonification of distributed traces"),
            ("search", "time travel debugger for generative art"),
            ("fetch", "https://rr-project.org/"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://plse.cs.washington.edu/daikon/"),
            ("search", "git bisect slow rebuild dependencies every commit"),
            ("search", "replay production queries without copying customer data"),
        ],
        "MutateKillResponse": [("search", "canvas id buffer picking technique")],
        "CrossExamResponse": [("search", "pixel history 2d canvas source mapping")],
        "FinalsVoteResponse": [("fetch", "https://github.com/BabylonJS/Spector.js")],
        "ChampionSynthesisResponse": [
            ("search", "OffscreenCanvas hit testing colour keyed buffer"),
            ("search", "babel plugin attach source location to function calls"),
        ],
    },
    P: {
        "DivergeResponse": [
            ("search", "postgres migration breaks application queries detect before deploy"),
            ("fetch", "https://github.com/sbdchd/squawk"),
            ("search", "semantic diff video editing timeline version control"),
            ("fetch", "https://github.com/AcademySoftwareFoundation/OpenTimelineIO"),
            ("search", "pg_stat_statements replay load test"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://github.com/nedbat/coveragepy"),
            ("fetch", "https://github.com/HypothesisWorks/hypothesis"),
            ("search", "sys.monitoring per call overhead local variables"),
            ("fetch", "https://sonic-pi.net/"),
        ],
        "MutateKillResponse": [("search", "libpg_query normalise statement fingerprint")],
        "CrossExamResponse": [("fetch", "https://github.com/pganalyze/libpg_query")],
        "FinalsVoteResponse": [("search", "developer tool adoption CI check versus new application")],
        "ChampionSynthesisResponse": [
            ("fetch", "https://github.com/xataio/pgroll"),
            ("search", "acceptance criteria deterministic replay testing"),
        ],
    },
}

PREFERENCES: dict[AgentId, list[str]] = {
    C: ["Pixel Alibi", "Chesterton", "Understudy", "Tripwire", "Mergecut", "Foley"],
    G: ["Pixel Alibi", "Chesterton", "Understudy", "Foley", "Tripwire", "Mergecut"],
    P: ["Understudy", "Pixel Alibi", "Chesterton", "Mergecut", "Tripwire", "Foley"],
}
WEAK = ("Tripwire", "Foley", "Mergecut")  # what each author kills unless told otherwise

LANDSCAPE: dict[AgentId, str] = {
    C: "The crowded part of this space explains things. Almost nothing verifies its own explanation, so I looked for claims a machine can test and a user can re-run.",
    G: "Developer tools are overwhelmingly walls of text. The open ground is anything you can see, hear or scrub through, especially for people who make visual work with code.",
    P: "The pains with budget behind them are the ones that page someone. Good candidates fit an existing workflow, give a yes or no answer and can be tested without trusting a model.",
}
REJECTED: dict[AgentId, list[str]] = {
    C: [
        "A documentation generator: it restates code and cannot be wrong in a detectable way.",
        "An assistant that answers questions about the repository: a chat wrapper by another name.",
    ],
    G: [
        "A 3D city view of the codebase: pretty once, useless twice.",
        "Voice control for the terminal: solves nothing.",
    ],
    P: [
        "Another CI dashboard: aggregation without a decision.",
        "Commit message writer: built into most editors already.",
    ],
}
RATIONALE: dict[AgentId, str] = {
    C: "{name} first because {strength}, and its boldest claim can be checked by the user in the first session. I marked down anything whose value depends on a model being right.",
    G: "{name}. You understand it before anyone finishes the sentence, and {strength}. The others are useful; this one is the one people will show each other.",
    P: "Ranking {name} first: {strength}. It has the clearest acceptance test and the smallest set of things that must all go right before a user gets value.",
}
