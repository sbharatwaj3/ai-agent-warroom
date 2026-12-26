"""Machine-readable lines inside prompts.

The prompt compiler writes them, the models use them as headings, and the mock provider parses
them so a mock run answers about the slots it was actually asked about.
"""

from __future__ import annotations

import re

_SLOT = r"(FINALIST-\d|[αβγδεζ])"
WORK_KINDS = ("plan", "contracts", "build", "fix", "attack", "duel_attack", "triage", "integrate")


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


def work_marker(kind: str, node_id: str, attempt: int = 1) -> str:
    """First line of every prompt of a build. Kinds: WORK_KINDS."""
    if kind not in WORK_KINDS:
        raise ValueError(f"unknown kind of work: {kind}")
    return f"### WORK {kind} {node_id} attempt {attempt}"


def find_work(prompt: str) -> tuple[str, str, int] | None:
    """(kind, node_id, attempt)"""
    m = re.search(r"^### WORK (\w+) ([a-z0-9-]+) attempt (\d+)\s*$", prompt, re.M)
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def files_marker(globs: list[str]) -> str:
    """Which files the work may touch; an attack gets the exact name of the one file it writes."""
    return "### FILES " + " ".join(globs)


def find_files(prompt: str) -> list[str]:
    m = re.search(r"^### FILES (.+)$", prompt, re.M)
    return m.group(1).split() if m else []
