"""What each mode asks for differently. Numbers (weights, damage) live in contracts.MODE_RULES."""

from __future__ import annotations

from crucible.contracts import ArenaMode, RoundKind

_D, _R, _M, _F, _S = (
    RoundKind.DIVERGE,
    RoundKind.RED_TEAM,
    RoundKind.MUTATE_OR_KILL,
    RoundKind.BLIND_FINALS,
    RoundKind.SYNTHESIS,
)

MODE_TEXT: dict[ArenaMode, dict[RoundKind, str]] = {
    ArenaMode.WARROOM: {
        _D: """\
This is the war room: originality and daily usefulness count the same, and a concept needs both.
Aim one concept straight at the most expensive pain in the brief, solved by a mechanism nobody has applied there. Let the other question the brief's framing: change who does the work, when it happens, or what gets measured, so that the pain does not arise.""",
        _R: """\
This is the war room: cover both ways a concept fails here. Ask first whether it already exists, then whether the people in the brief would still be using it after a month. Attack whichever answer is worse.""",
        _M: """\
This is the war room: keep the concept whose best day-30 user you can describe most concretely. If the attacks left one concept clever and the other needed, keep the needed one and make it cleverer.""",
        _F: """\
This is the war room: originality and utility weigh the same. A brilliant thing nobody would open twice and a useful thing that already exists lose for equal and opposite reasons.""",
        _S: """\
This is the war room: the reader decides tomorrow whether to spend the next month on this. Give the first week in enough detail to act on, and be frank about the assumption that carries the most weight.""",
    },
    ArenaMode.TRIBUNAL: {
        _D: """\
This is the tribunal: every claim will be cross-examined, and the technical spine carries the most weight.
Build each concept from statements a hostile reader could check: a named product, a documented limit, a number shown with its arithmetic. Leave out what you cannot support. In the spine, state the claim the whole concept rests on and the evidence for it. A modest claim that holds beats a grand one that falls.""",
        _R: """\
This is the tribunal: you are the prosecutor, and an examiner will check each charge and can overrule it.
Write every charge in three parts: the sentence in the concept you dispute, quoted; the exhibit that contradicts it, meaning the source or the arithmetic, and what it says; and what follows if the exhibit is right. A charge with no exhibit is MINOR at most.""",
        _M: """\
This is the tribunal: the rebuilt concept is cross-examined next, against these same charges.
Plead to each one. Either concede and change the design so the charge has nothing left to describe, or contest it with an exhibit of your own. Remove any claim in the survivor you could not defend to someone reading the source beside you.""",
        _F: """\
This is the tribunal: rank on what has been proven. The examiner ruled on the same text you are reading, so a sustained charge still stands and counts in full unless you can show the ruling is wrong. An overruled charge counts for nothing. Between a proven modest claim and an unproven large one, rank the proven one higher.""",
        _S: """\
This is the tribunal: the blueprint is the written judgment. Put the evidence beside each load-bearing claim, mark what is still assumed, and order the milestones so the least proven claim is tested first. In the critiques section, answer sustained charges one by one.""",
    },
    ArenaMode.COLOSSEUM: {
        _D: """\
This is the colosseum: originality counts for almost half the score, and the safe idea loses to the bold one.
Both concepts should be bets a sensible committee would turn down. Take the assumption everyone in this field designs around, remove it, and work out what becomes possible. Bold means one strange mechanism carried through to its consequences; it does not mean bigger, and it does not excuse a missing spine. In `novelty_bet`, name the belief most experts would dispute and the cheapest experiment that would settle it.""",
        _R: """\
This is the colosseum: hits cost more here, and a concept worn down to nothing is killed whatever its author wants, so a careless FATAL can execute a good idea.
Strangeness is not a flaw and is never grounds for an attack. Timidity is: when a concept is a familiar product with one surprising adjective, show the familiar product underneath. For the truly bold ones, go for the single experiment that would prove them impossible.""",
        _M: """\
This is the colosseum: when both could live, keep the bolder one. Do not answer an attack by backing towards something that already exists; a concept that survives by becoming ordinary loses the final. If an attack shows the bet does not go far enough, go further.""",
        _F: """\
This is the colosseum: reward nerve. Between a safe concept with no open questions and a bold one with a risk that can be tested in a week, put the bold one first. Mark down boldness only when it depends on something impossible, never because it is unproven.""",
        _S: """\
This is the colosseum: this idea won because of its bet, so do not sand the bet off. Make the first milestone the cheapest experiment that could prove the bet wrong, and say what the result has to be to go on. Everything that is not the bet should be boring, borrowed and small.""",
    },
    ArenaMode.STUDIO: {
        _D: """\
This is the studio: clarity and restraint. Focus weighs more here than in any other arena.
Give each concept one central object and one thing a person does with it. If you need the word "and" to explain it, cut until you do not. In the spine, describe the few parts it is made of and why there is no further part. Say what the concept refuses to do, and why the refusal makes it better.""",
        _R: """\
This is the studio: test the design's economy. For each concept, find the part that could be removed without anyone missing it, or the place where two ideas are pretending to be one. If the design is already as small as it can be, look for the moment a first-time user would hesitate, and attack that.""",
        _M: """\
This is the studio: treat every accepted attack as a reason to remove something. Before writing, list the survivor's parts to yourself and strike the weakest. The rewritten concept should be shorter than the original and easier to picture.""",
        _F: """\
This is the studio: prefer the concept you could explain to a stranger in one breath and still find interesting tomorrow. Judge the structure: few parts, each necessary, fitting together without glue. Completeness earns nothing.""",
        _S: """\
This is the studio: write it as a short, well-edited design essay that happens to be buildable. Settle questions instead of listing options. Name the few parts, the boundary of each and what passes between them. Give what is left out the same care as what is kept, with a reason for each omission.""",
    },
}
