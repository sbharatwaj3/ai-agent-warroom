"""Machine-readable lines inside prompts.

The prompt compiler writes them, the models use them as headings, and the mock provider parses
them so a mock run answers about the slots it was actually asked about.
"""

from __future__ import annotations

import re

_SLOT = r"(FINALIST-\d|[αβγδεζ])"


def concept_marker(slot: str) -> str:
    return f"### CONCEPT {slot}"


def attack_marker(attack_id: str, target_slot: str) -> str:
    return f"### ATTACK {attack_id} -> {target_slot}"


def doomed_marker(slot: str) -> str:
    return f"### MUST KILL {slot}"


def find_concept_slots(prompt: str) -> list[str]:
    return re.findall(rf"^### CONCEPT {_SLOT}\s*$", prompt, re.M)


def find_attack_markers(prompt: str) -> list[tuple[str, str]]:
    return re.findall(rf"^### ATTACK (A\d+) -> {_SLOT}\s*$", prompt, re.M)


def find_doomed_slot(prompt: str) -> str | None:
    m = re.search(rf"^### MUST KILL {_SLOT}\s*$", prompt, re.M)
    return m.group(1) if m else None
