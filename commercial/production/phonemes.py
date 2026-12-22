"""Dialogue timing and visemes derived from the spoken line and its WAV duration."""

from __future__ import annotations

import re

VISEMES = {
    "a": "open",
    "e": "open",
    "i": "open",
    "o": "round",
    "u": "round",
    "w": "round",
    "m": "closed",
    "b": "closed",
    "p": "closed",
    "f": "teeth",
    "v": "teeth",
}


def viseme_for(char: str) -> str:
    return VISEMES.get(char.lower(), "mid")


def dialogue_timeline(spoken: str, start: float, duration: float) -> list[dict[str, float | str]]:
    letters = [char for char in spoken if char.isalpha()]
    if not letters or duration <= 0:
        return [{"start": start, "end": start + max(duration, 0.0), "viseme": "closed"}]
    step = duration / len(letters)
    timeline = []
    for index, char in enumerate(letters):
        cue_start = start + index * step
        timeline.append(
            {
                "start": round(cue_start, 3),
                "end": round(cue_start + step, 3),
                "viseme": viseme_for(char),
                "char": char,
            }
        )
    return timeline


def viseme_at(timeline: list[dict[str, float | str]], moment: float) -> str:
    for cue in timeline:
        if float(cue["start"]) <= moment < float(cue["end"]):
            return str(cue["viseme"])
    return "closed"


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text)
