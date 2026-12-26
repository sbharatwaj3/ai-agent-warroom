"""The demo debate behind the mock provider: one everyday question, six ideas, twelve attacks, three voices.

Whatever is typed, the demo answers DEMO_BRIEF, so that what is on screen always fits the question on screen.
Everything is keyed by codename. Text that describes a concept never repeats its codename, because rounds 1
and 3 stream it before authorship is safe to reveal.
"""

from __future__ import annotations

from crucible.contracts import AgentId, IdeationBrief

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT

DEMO_BRIEF = IdeationBrief(
    topic="I keep losing touch with close friends who moved to other cities. What could I build that really fixes that?",
    domain="friendship",
    constraints=["Works for people who are busy and bad at replying", "Something I could build in a few weekends"],
    kill_list=["Another chat app", "Reminders that make me feel guilty", "Anything with a feed, likes or streaks"],
)
READING: dict = {
    "ask": "Something you can build that keeps far-away friendships alive without extra effort.",
    "audience": "Close friends in different cities, all busy",
    "must": ["Work for people who rarely reply", "Be buildable in a few weekends"],
    "avoid": ["A new chat app", "Guilt or nagging", "Feeds, likes and streaks"],
    "unclear": ["Do your friends have to install or buy anything?", "Is it for one friend at a time, or the whole group?"],
}

CONCEPTS: dict[str, dict] = {
    "Porch Light": {
        "author": C,
        "scores": (9, 8, 9, 9),
        "one_liner": "A small lamp that glows when a far-away friend is free to talk right now, so nobody has to ask.",
        "demo_moment": "Maya is doing the dishes in Leeds. The lamp on her shelf turns warm orange: Sam, in Lisbon, has just sat down with a coffee. She taps it once, her phone rings, and they are talking before the water is cold. Nobody planned anything.",
        "why_existing_tools_fail": "Messaging apps show who is online, not who would like a call. Shared calendars turn friendship into a meeting. The hard part was never the call, it was not knowing whether now is a bad time.",
        "cited_existing_tools": [
            "Filimin friendship lamps - https://www.filimin.com",
            "Marco Polo - https://www.marcopolo.me",
            "Doodle - https://doodle.com",
        ],
        "hard_technical_spine": "Decide that somebody is free without asking them. The phone combines three quiet signals on the device itself (at home, not in a meeting, screen idle), and only ever sends one bit: glow or no glow. A glow fades after ten minutes, so it is never out of date.",
        "day_30_retention_hook": "The lamp learns which evenings really turn into calls, and glows more often on those.",
        "kill_list_compliance": "No messages, no feed and nothing to answer. A lamp that is ignored simply goes dark.",
        "novelty_bet": "People do not need reminding that they miss somebody. They need to know that right now is fine.",
        "kill_reason": "Two lamps have to be bought, posted and plugged in before anything happens. Most friendships will not get past the shopping.",
        "mutations": {
            G: "No lamp is needed to begin: the first version is a coloured dot on the phone's lock screen, and the lamp comes later for those who want one.",
            P: "The glow is now something you switch on yourself with one tap, for ten minutes. Nothing is guessed from your phone.",
        },
        "mutated_one_liner": "Tap once to say you have ten free minutes: a light glows at your friend's place, and one tap back starts the call.",
        "strength": "it removes the one question that stops people calling",
        "flaw": "Different time zones could mean the light only ever glows at the wrong hour; show each pair their overlap first.",
        "audience": "Pairs of close friends in different cities who like talking and hate arranging it.",
        "stack": "A small web app with a lock-screen widget, push notifications, and an optional Wi-Fi lamp later",
        "modules": [
            ("switch", "One tap that says 'I have ten minutes', and turns itself off again."),
            ("glow", "Shows the light on the other side within a second, as a widget or a lamp."),
            ("connect", "A tap on the light starts an ordinary phone or video call."),
            ("overlap", "Works out the hours when both people are usually awake and free."),
        ],
        "plain": {
            "what_it_is": "One tap tells a friend that you have ten free minutes. A light glows at their place, and if they tap it, your phones ring.",
            "example": "Maya is doing the dishes in Leeds when the light on her shelf turns orange. Sam, in Lisbon, has just sat down with a coffee. She taps it, her phone rings, and they are talking before the water is cold. Nobody planned anything.",
            "steps": [
                "You tap once when you have a few minutes to spare.",
                "A light glows on your friend's phone, or on a small lamp if they have one.",
                "If they tap it, an ordinary call starts.",
                "If they do not, the light goes out after ten minutes and nobody is told.",
            ],
            "covers": ["You talk to friends far away without arranging it first.", "Nobody has to write or answer a message."],
            "leaves_out": ["Friends who never pick up the phone. It helps two people who like to talk."],
            "first_version": "Two phones that can light each other up and start a call. No lamp yet, and nothing to buy.",
            "doubt": "If you live many hours apart, the light may only ever glow at the wrong time of day.",
        },
        "flow": "you tap -> glow at your friend's place -> they tap -> the call starts",
        "milestones": [
            "Two phones: a tap on one lights the other in under a second.",
            "A tap on the light starts a call.",
            "The light goes out by itself after ten minutes.",
            "Two friends use it for a week and have at least two unplanned calls.",
        ],
        "tests": [
            "A light is never on for longer than ten minutes.",
            "Ignoring a light tells nobody that it was ignored.",
            "It works when one of the two phones was offline.",
            "Nothing but on or off ever leaves the phone.",
        ],
    },
    "Question Jar": {
        "author": C,
        "scores": (6, 7, 8, 6),
        "one_liner": "Every Sunday you and a friend get the same question, and neither sees the answer until both have written one.",
        "demo_moment": "Sunday evening. The question is 'What did you almost tell me this month?' Ana writes three lines and sees only a sealed envelope. An hour later Tom answers, both envelopes open at once, and they are still writing at midnight.",
        "why_existing_tools_fail": "Group chats reward quick jokes, not real answers. Question games are made for one evening on one sofa. None of them makes both people give something before either one takes.",
        "cited_existing_tools": [
            "Storyworth - https://www.storyworth.com",
            "BeReal - https://bereal.com",
        ],
        "hard_technical_spine": "Three hundred questions that do not feel like homework, ordered so that they become more personal only as fast as both people's answers do.",
        "day_30_retention_hook": "After a year there is a small book of fifty answers from each of you.",
        "kill_list_compliance": "No feed: one question, two people, once a week.",
        "novelty_bet": "Waiting for each other is what makes an answer honest.",
        "kill_reason": "The person who never replies is exactly the person this was meant for, and the seal only makes their silence louder.",
        "mutations": {
            G: "Answers can be spoken: hold a button and talk for a minute, no typing needed.",
            P: "A week without an answer quietly passes. The question changes and nobody is told.",
        },
        "mutated_one_liner": "One spoken question a week for two friends, opened only when both have answered, and forgotten when they have not.",
        "strength": "it gets real answers out of people who usually send a thumbs-up",
        "flaw": "Good questions run out; plan where the next three hundred come from.",
        "audience": "Friends who used to talk all night and now send birthday messages.",
        "stack": "A web app, email or text delivery, voice notes",
        "modules": [
            ("deck", "Holds the questions and picks the next one for each pair."),
            ("envelope", "Keeps an answer sealed until the other one arrives."),
            ("voice", "Records a minute of speech instead of typing."),
            ("book", "Collects a year of answers to keep."),
        ],
        "flow": "question -> two sealed answers -> both open -> the book",
        "milestones": [
            "One question reaches two people by text message.",
            "Answers stay sealed until both are in.",
            "Voice answers work on any phone.",
        ],
        "tests": [
            "Nobody can see one answer early.",
            "A missed week never sends a second message.",
            "Either person can delete everything.",
        ],
    },
    "Same Supper": {
        "author": G,
        "scores": (10, 8, 9, 8),
        "one_liner": "Once a month you and a far-away friend cook the same meal at the same time, together on a call.",
        "demo_moment": "Friday, seven o'clock. Two kitchens, two cities, one tomato pasta. The app says 'onions in, both of you', and Priya's sizzle comes through Jonas's phone a second after his own. Twenty minutes later they sit down opposite each other and eat.",
        "why_existing_tools_fail": "A video call needs a topic and dies without one. Recipe apps are for cooking alone. Watching a film together means not talking. Cooking keeps your hands busy, gives you something to laugh about and ends with dinner.",
        "cited_existing_tools": [
            "Teleparty - https://www.teleparty.com",
            "TheMealDB - https://www.themealdb.com",
            "Marco Polo - https://www.marcopolo.me",
        ],
        "hard_technical_spine": "Keep two kitchens in step. Every recipe is cut into short steps with a known length, and the app always holds the faster cook back with a small job, so that both plates are ready within two minutes of each other.",
        "day_30_retention_hook": "Both people already have to eat. The date is set at the table for next month, while you are still having a good time, and your shared cookbook grows by one meal.",
        "kill_list_compliance": "No messages, no reminders and no feed. It uses an evening you were going to cook anyway.",
        "novelty_bet": "Friends drift because they stop doing things together, not because they stop talking.",
        "kill_reason": "Finding one free evening in two calendars is the very problem these friends already have.",
        "mutations": {
            C: "It is no longer a recipe app: any dish you both know works, and the app only keeps the two kitchens in step.",
            P: "The next date is agreed at the table, not by message, and either of you can move it once with a single tap, no reason needed.",
        },
        "mutated_one_liner": "One evening a month, two kitchens cook the same dish in step on a call, and the next date is set before dessert.",
        "strength": "you can picture the evening at once, and it uses time people already spend",
        "flaw": "The first dinner takes some courage; start with a fifteen-minute dish and only four ingredients.",
        "audience": "Close friends in different cities who both have a kitchen and a phone.",
        "stack": "A web page both people open, a shared timer, and the video call they already use",
        "modules": [
            ("table", "Pairs two friends and holds the date of the next dinner."),
            ("dish", "Turns a recipe into short steps with a known length."),
            ("metronome", "Keeps both kitchens on the same step and gives the faster cook a small job."),
            ("dessert", "Asks for the next date before anyone hangs up."),
        ],
        "flow": "pick a dish -> two shopping lists -> cook in step -> eat -> set the next date",
        "milestones": [
            "Two phones show the same step at the same moment.",
            "One four-ingredient dish cooked in two kitchens, ready within two minutes of each other.",
            "The next date is set from the table in one tap.",
            "Three pairs of friends cook a second dinner without being asked.",
        ],
        "tests": [
            "Both phones change step within one second of each other.",
            "A lost connection comes back on the right step.",
            "Moving a dinner never asks for a reason.",
            "Nobody gets a message between two dinners.",
        ],
    },
    "Window Seat": {
        "author": G,
        "scores": (8, 3, 4, 7),
        "one_liner": "An old tablet on the kitchen wall becomes a live window into your friend's kitchen.",
        "demo_moment": "Saturday morning. Leo pours his coffee and waves at the wall. In the frame, eight hundred kilometres away, Nadia waves back with a piece of toast. Neither says a word for ten minutes.",
        "why_existing_tools_fail": "Every call has a beginning and an end, so it needs a reason. A window needs none.",
        "cited_existing_tools": [
            "Locket - https://locket.camera",
            "Home Assistant - https://www.home-assistant.io",
        ],
        "hard_technical_spine": "A video link that stays open for hours on an old tablet, blurs itself until both people are in the room, and never records.",
        "day_30_retention_hook": "It becomes part of the room, like a clock.",
        "kill_list_compliance": "Nothing to type, nothing to scroll.",
        "novelty_bet": "Being near somebody matters more than talking to them.",
        "kill_reason": "It is a camera that is always on in somebody's kitchen. The first visitor who notices it ends the experiment.",
        "mutations": {
            C: "The window opens only on Sunday mornings, for two hours, and is a photo frame the rest of the week.",
            P: "The picture stays blurred until both people touch the frame.",
        },
        "mutated_one_liner": "A picture frame that turns into a window to your friend's kitchen every Sunday morning, once you have both touched it.",
        "strength": "it is company without the effort of talking",
        "flaw": "Families and flatmates did not agree to a camera; ask everybody who lives there.",
        "audience": "Two households that miss each other's company.",
        "stack": "An old tablet, a web page and a direct video link",
        "modules": [
            ("frame", "Shows photos until the window opens."),
            ("window", "Holds the live link between the two kitchens."),
            ("curtain", "Blurs the picture until both sides touch it."),
        ],
        "flow": "photo frame -> both touch -> live window -> photo frame",
        "milestones": [
            "A link between two old tablets that survives two hours.",
            "The curtain opens only when both people touch it.",
            "One month of Sundays between two real homes.",
        ],
        "tests": [
            "Nothing is ever recorded.",
            "The picture is blurred unless both people said yes.",
            "Pulling out the plug is always a safe way to stop it.",
        ],
    },
    "Loose Ends": {
        "author": P,
        "scores": (8, 8, 7, 8),
        "one_liner": "Finds the thing you and a friend never finished talking about, and gives it back to you as an opening line.",
        "demo_moment": "You have not written to Chris since May. You open his name and see one line: 'He was waiting to hear about the flat in Porto. Did he get it?' You ring him. He got it, and he has been wanting to tell somebody.",
        "why_existing_tools_fail": "Contact managers tell you when you last spoke, which only makes you feel bad. None of them tells you what to say, and not knowing what to say is why the message never gets sent.",
        "cited_existing_tools": [
            "Monica - https://www.monicahq.com",
            "Signal - https://signal.org",
        ],
        "hard_technical_spine": "Read an exported chat on your own computer and find open threads: questions nobody answered, plans without an ending, news still pending. Keep only the ones that are still interesting months later.",
        "day_30_retention_hook": "Every call ends with new unfinished stories, so there is always a next opening line.",
        "kill_list_compliance": "It never reminds you. It waits until you open a friend's name.",
        "novelty_bet": "People go quiet because they lack a good first sentence, not because they lack the time.",
        "kill_reason": "It reads the private messages of a friend who never agreed to that, and no opening line is worth that conversation.",
        "mutations": {
            C: "It is not a contact manager any more: no dates, no list of neglected people, only one open story at a time.",
            G: "It no longer reads your messages. After a call you say one sentence about what is still open, and that is all it keeps.",
        },
        "mutated_one_liner": "After each call, say in one sentence what is still open. Months later it is your perfect first line.",
        "strength": "it solves the blank page that stops every message to an old friend",
        "flaw": "It has nothing to offer for friends you have already lost touch with; ask for one memory at the start.",
        "audience": "People who think of a friend often and never know how to begin.",
        "stack": "A small app with voice notes and storage on the phone only",
        "modules": [
            ("note", "Takes one spoken sentence right after a call."),
            ("shelf", "Keeps the open stories for each friend, on the phone only."),
            ("opener", "Turns the best one into a first line when you open a name."),
        ],
        "flow": "call -> one spoken sentence -> months pass -> your opening line",
        "milestones": [
            "One tap after a call records a sentence.",
            "Opening a friend shows exactly one line.",
            "Ten people send a message they had been putting off.",
        ],
        "tests": [
            "Nothing leaves the phone.",
            "It never sends a notification.",
            "A finished story does not come back.",
        ],
    },
    "Orbit": {
        "author": P,
        "scores": (4, 6, 6, 5),
        "one_liner": "Ranks your friends by how long it has been and tells you each morning who to call today.",
        "demo_moment": "Eight o'clock. One name on the screen: 'Elif, 74 days.' One button: 'Call.' You press it on the way to work, and she drops back to the bottom of the list.",
        "why_existing_tools_fail": "A phone's contact list is alphabetical, as if friendship were a phone book. Calendars only know birthdays.",
        "cited_existing_tools": [
            "Monica - https://github.com/monicahq/monica",
            "Doodle - https://doodle.com",
        ],
        "hard_technical_spine": "Learn the natural rhythm of each friendship from past calls, and raise a name only when the gap is unusual for that person.",
        "day_30_retention_hook": "The list gets more accurate with every call.",
        "kill_list_compliance": "One name a day and no counting of points.",
        "novelty_bet": "A short decision each morning beats good intentions.",
        "kill_reason": "It is a to-do list with people on it. The day your friend finds out that they were a task, you have lost more than a call.",
        "mutations": {
            C: "The number of days is gone. You see a photo of the two of you and nothing else.",
            G: "It offers a name only when you open it, on your own initiative.",
        },
        "mutated_one_liner": "Open it when you have ten minutes and it shows one old photo of you with a friend you have not called.",
        "strength": "it takes the choosing out of keeping in touch",
        "flaw": "It must never look like a debt; test every word with people who feel guilty easily.",
        "audience": "People with many friends and no system.",
        "stack": "A phone app that reads the call log",
        "modules": [
            ("rhythm", "Learns how often each pair usually talks."),
            ("photo", "Finds a picture of the two of you."),
            ("call", "Starts the call in one tap."),
        ],
        "flow": "call log -> rhythm -> one photo -> call",
        "milestones": [
            "Reads the call log and finds each friend's rhythm.",
            "Shows one photo, never a number.",
            "Two weeks of daily use by five people.",
        ],
        "tests": [
            "No screen shows how long it has been.",
            "A friend can never appear two days in a row.",
            "It works with no internet connection.",
        ],
    },
}

# (attacker, target): severity, verdict, argument, demanded fix, evidence, ruling, reason for the ruling
ATTACKS: dict[tuple[AgentId, str], tuple] = {
    (G, "Porch Light"): (
        "MAJOR", "GIMMICK_TRAP",
        "It is lovely for a week and furniture after that. Before the first glow two people have to buy a lamp, set it up and post one abroad. Most will never get that far.",
        "Make it work today, with nothing to buy.",
        ["https://www.filimin.com"], "SUSTAINED",
        "Lamps like this are already sold in pairs. The effort before the first call is real.",
    ),
    (P, "Porch Light"): (
        "FATAL", "FEASIBILITY_BREAK",
        "A phone cannot know that you feel like talking. At home, no meeting and an idle screen also describes somebody who is asleep. A light that is wrong three times is ignored for ever.",
        "Let people say it themselves instead of guessing.",
        ["https://www.home-assistant.io"], "SUSTAINED",
        "The three signals show where somebody is, not whether they want a call.",
    ),
    (G, "Question Jar"): (
        "FATAL", "CLONE_FOUND",
        "Storyworth has sent people a weekly question for years. Swapping grandparents for friends and hiding the answers is a setting, not a new idea.",
        "Do something with the two answers that no weekly email can.",
        ["https://www.storyworth.com"], "OVERRULED",
        "That product collects one person's stories. Two people opening at the same moment is a different thing.",
    ),
    (P, "Question Jar"): (
        "MAJOR", "FEASIBILITY_BREAK",
        "You said your friends are bad at replying. This needs a written reply from both of them every single week. One missed Sunday and both answers stay locked.",
        "Make it survive somebody who does not answer.",
        [], "SUSTAINED",
        "The brief says it itself: these people rarely reply.",
    ),
    (C, "Same Supper"): (
        "MAJOR", "CLONE_FOUND",
        "Cooking together on a video call was everybody's lockdown hobby, and it needs no app. Pick a recipe, start a call, done. What is left to build?",
        "Name the one thing a plain video call cannot do.",
        ["https://www.teleparty.com", "https://www.themealdb.com"], "OVERRULED",
        "Neither exhibit keeps two kitchens on the same step. A plain call leaves that to luck.",
    ),
    (P, "Same Supper"): (
        "MAJOR", "FEASIBILITY_BREAK",
        "Two busy people have to be free on the same evening with the same shopping done. That is harder than answering a message, and they already fail at messages.",
        "Show how the second dinner gets a date without ten messages.",
        ["https://doodle.com"], "SUSTAINED",
        "As pitched, nothing explains how the date is found.",
    ),
    (C, "Window Seat"): (
        "FATAL", "GIMMICK_TRAP",
        "It is a camera that is always on in your kitchen. Charming in a film. At home, somebody walks past in a towel on day two and the tablet goes in a drawer.",
        "Make it closed by default.",
        [], "SUSTAINED",
        "The pitch never says who else can be seen, or how they agree to it.",
    ),
    (P, "Window Seat"): (
        "MAJOR", "SHALLOW_SPINE",
        "This is a video call that nobody hangs up. Any old tablet does it tonight with the apps it already has.",
        "Say what is new apart from leaving it switched on.",
        ["https://www.home-assistant.io"], "OVERRULED",
        "A link that stays open for hours and hides itself takes more work than the attack allows, though not much more.",
    ),
    (C, "Loose Ends"): (
        "MAJOR", "CLONE_FOUND",
        "Monica already keeps notes about friends, for free: what you talked about, what to ask next time. This is one field of that app with a nicer name.",
        "Show what it does that a note cannot.",
        ["https://www.monicahq.com", "https://github.com/monicahq/monica"], "OVERRULED",
        "The exhibit stores what you type. It does not hand you the one open story as a first line.",
    ),
    (G, "Loose Ends"): (
        "FATAL", "FEASIBILITY_BREAK",
        "It has to read years of private messages, and half of them were written by a friend who never agreed. The moment you explain how it knew, the call gets awkward.",
        "Get the open stories without reading anybody's messages.",
        ["https://signal.org"], "SUSTAINED",
        "As pitched it needs the other person's private words.",
    ),
    (C, "Orbit"): (
        "FATAL", "FEASIBILITY_BREAK",
        "You asked for no guilt, and this opens every morning with the number of days you have failed somebody. By the second week people avoid the app and the friend.",
        "Remove the number, or remove the ranking.",
        ["https://www.monicahq.com"], "SUSTAINED",
        "It breaks a rule of the brief in its first sentence.",
    ),
    (G, "Orbit"): (
        "MAJOR", "SCOPE_BLOAT",
        "Reading the call log, learning rhythms, ranking people and picking times is four projects. Not one of them makes a call more fun.",
        "Keep one of the four.",
        [], "SUSTAINED",
        "Each part is real work, and the pitch does not say which comes first.",
    ),
}

THOUGHTS: dict[AgentId, dict[str, list[str]]] = {
    C: {
        "DivergeResponse": [
            "Reading the question again. The friend is not the problem and neither is the phone. So what stops people from calling?",
            "Most tools here remind people. A reminder assumes that they forgot, and I do not think they did. I think they do not want to interrupt.",
            "Dropping everything that needs a reply. The brief says that these people do not reply.",
            "I want something that still works in a week when nobody makes an effort.",
        ],
        "RedTeamResponse": [
            "Reading each idea for the sentence it hopes I will not check.",
            "Asking whether this exists already under another name. For two of these I think it does.",
            "An attack without a way out is only noise. Writing both.",
        ],
        "MutateKillResponse": [
            "Keeping the one whose main promise survives its worst attack, even if the other one sounds nicer.",
            "One objection is simply right. The idea has to change, not the wording.",
        ],
        "CrossExamResponse": ["Judging the evidence, not how well it is written.", "Opening the page before I believe it."],
        "FinalsVoteResponse": ["Which one would still be used in the third month, by people who are bad at this?"],
        "ChampionSynthesisResponse": [
            "The attacks that held up become requirements, not footnotes.",
            "Putting the riskiest promise first, so that it is tested on the first weekend.",
        ],
    },
    G: {
        "DivergeResponse": [
            "Start with the scene. What would two friends be doing when this works?",
            "Everything out there is about talking. But good friends rarely sit down to talk. They cook, drive, wait, fix things, and the talking happens on the side.",
            "No chat, no feed, no streaks.",
            "If it takes a paragraph to explain, it will not survive a Friday evening.",
        ],
        "RedTeamResponse": [
            "Playing each scene in my head with two tired people on a wet Tuesday.",
            "Which of these is exciting on the first day and in a drawer on the ninth? At least one is a present, not a habit, and I want to say exactly why.",
            "Looking for the product that did it first.",
        ],
        "MutateKillResponse": [
            "The charming one goes if it cannot earn its place. The one that changes a normal evening stays.",
            "That attack stings because it is right. Making the fix part of the fun.",
        ],
        "CrossExamResponse": ["Does the evidence show this, or only something close to it?"],
        "FinalsVoteResponse": ["Which one would I tell a friend about tonight?"],
        "ChampionSynthesisResponse": [
            "The first evening is the product. Working outwards from there.",
            "Keeping it small, so that the one thing it does feels effortless.",
        ],
    },
    P: {
        "DivergeResponse": [
            "Listing the moments where contact breaks down, then looking for the one that can be fixed.",
            "A good idea needs a clear trigger and a small action. Anything that depends on two people forming a habit at the same time starts with a handicap.",
            "Estimating how many weekends each idea takes.",
            "Rejecting three ideas because nobody could tell whether they worked.",
        ],
        "RedTeamResponse": [
            "Testing each promise on a bad week, not on a good one.",
            "What happens when one of the two does nothing? Three of these have no answer to that.",
            "Being honest about how serious each problem is.",
        ],
        "MutateKillResponse": [
            "Comparing what is still wrong with each one after the best possible fix.",
            "Cutting until every step can be tested.",
        ],
        "CrossExamResponse": ["If the idea as written cannot keep its own promise, the attack stands."],
        "FinalsVoteResponse": ["Counting how many things must go right before two people are talking."],
        "ChampionSynthesisResponse": [
            "Turning the debate into parts, steps and tests.",
            "Every attack that held up gets a test, so that the problem cannot come back.",
        ],
    },
}

SEARCHES: dict[AgentId, dict[str, list[tuple[str, str]]]] = {
    C: {
        "DivergeResponse": [
            ("search", "why adults lose touch with close friends after moving"),
            ("search", "lamp that lights up when a friend touches theirs"),
            ("fetch", "https://www.filimin.com"),
            ("search", "people underestimate how much friends like an unexpected call study"),
            ("fetch", "https://www.storyworth.com"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://www.teleparty.com"),
            ("search", "app that remembers what you talked about with friends"),
            ("fetch", "https://www.monicahq.com"),
            ("search", "always-on video link between two homes experience"),
        ],
        "MutateKillResponse": [("search", "lock screen widget update delay limits")],
        "CrossExamResponse": [("fetch", "https://doodle.com")],
        "FinalsVoteResponse": [("search", "cooking together on video call long distance friends")],
        "ChampionSynthesisResponse": [
            ("search", "keep two browsers on the same timer accurately"),
            ("fetch", "https://www.themealdb.com"),
        ],
    },
    G: {
        "DivergeResponse": [
            ("search", "things long distance friends do together that are not calls"),
            ("fetch", "https://www.teleparty.com"),
            ("search", "eating together and closeness research"),
            ("search", "always on video portal two living rooms"),
            ("fetch", "https://locket.camera"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://www.storyworth.com"),
            ("search", "friendship lamp reviews after six months"),
            ("search", "export chat history privacy other person consent"),
        ],
        "MutateKillResponse": [("search", "easy meals with four ingredients and fifteen minutes")],
        "CrossExamResponse": [("search", "phone sensors detect whether someone is available to talk")],
        "FinalsVoteResponse": [("fetch", "https://www.marcopolo.me")],
        "ChampionSynthesisResponse": [
            ("search", "recipe steps with timings open data"),
            ("search", "shared countdown timer two phones web"),
        ],
    },
    P: {
        "DivergeResponse": [
            ("search", "what stops people from messaging an old friend"),
            ("fetch", "https://www.monicahq.com"),
            ("search", "how often do close friends talk after one moves away"),
            ("fetch", "https://github.com/monicahq/monica"),
            ("search", "first message to a friend after a long silence"),
        ],
        "RedTeamResponse": [
            ("fetch", "https://www.home-assistant.io"),
            ("fetch", "https://doodle.com"),
            ("search", "how many people keep up a weekly habit with a partner"),
            ("fetch", "https://www.filimin.com"),
        ],
        "MutateKillResponse": [("search", "voice note to text on the phone without internet")],
        "CrossExamResponse": [("fetch", "https://www.storyworth.com")],
        "FinalsVoteResponse": [("search", "social habits that last longer than three months")],
        "ChampionSynthesisResponse": [
            ("fetch", "https://www.themealdb.com"),
            ("search", "testing two devices in sync"),
        ],
    },
}

PREFERENCES: dict[AgentId, list[str]] = {
    C: ["Same Supper", "Porch Light", "Loose Ends", "Question Jar", "Orbit", "Window Seat"],
    G: ["Porch Light", "Same Supper", "Loose Ends", "Window Seat", "Question Jar", "Orbit"],
    P: ["Porch Light", "Loose Ends", "Same Supper", "Orbit", "Question Jar", "Window Seat"],
}
WEAK = ("Question Jar", "Window Seat", "Orbit")  # what each author kills unless told otherwise

LANDSCAPE: dict[AgentId, str] = {
    C: "Most products here remind people or give them another place to type. Hardly any of them ask why a person who misses a friend still does not call.",
    G: "Everything is built around talking. Hardly anything lets two people simply do something together from two different places.",
    P: "Existing tools count the days since you last spoke. None of them helps with the first sentence, which is where people get stuck.",
}
REJECTED: dict[AgentId, list[str]] = {
    C: [
        "A smarter reminder: people have not forgotten their friends.",
        "A private social network for five people: a feed by another name.",
    ],
    G: [
        "Online board games: they need free time and the same taste.",
        "A shared photo album: nice to have and easy to forget.",
    ],
    P: [
        "Messages written by AI: a friend would rather hear nothing.",
        "A yearly reunion planner: once a year is not staying in touch.",
    ],
}
RATIONALE: dict[AgentId, str] = {
    C: "{name} first, because {strength}. I marked down every idea that only works if both people make an effort at the same time.",
    G: "{name}. You understand it before anybody finishes the sentence, and {strength}. The others are useful. This one people will tell each other about.",
    P: "{name} first: {strength}. Fewer things have to go right before two people are talking to each other.",
}
