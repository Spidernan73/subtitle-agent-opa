"""SRT parser and deterministic QC profile for this assignment, using integer milliseconds."""
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Cue:
    i: int
    start: int
    end: int
    text: str


STAMP = r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})"
RANGE = re.compile(STAMP + r"\s+-->\s+" + STAMP)
TAGS = re.compile(r"</?(?:i|b|u)>", re.I)


def ms(h, m, s, t):
    return int(h)*3600000 + int(m)*60000 + int(s)*1000 + int(t)


def read_srt(path):
    body = unicodedata.normalize("NFC", Path(path).read_text(encoding="utf-8-sig"))
    blocks = re.split(r"\n[ \t]*\n+", body.strip("\n"))
    cues = []
    for i, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if len(lines) < 2 or lines[0].strip() != str(i):
            raise ValueError(f"SRT numbering at {i}")
        match = RANGE.fullmatch(lines[1].strip())
        if not match:
            raise ValueError(f"SRT timestamps at {i}")
        ticks = match.groups()
        start, end = ms(*ticks[:4]), ms(*ticks[4:])
        if start >= end or (cues and start < cues[-1].start):
            raise ValueError(f"SRT time order at {i}")
        cues.append(Cue(i, start, end, "\n".join(lines[2:])))
    return cues


def visible(text):
    return [TAGS.sub("", line).strip() for line in text.split("\n")]


def joined(cues):
    return " ".join(" ".join(visible(c.text)) for c in cues).strip()


def cps(c):
    return len(" ".join(visible(c.text))) * 1000 / (c.end-c.start)


def inspect(cues):
    issues = []
    previous_end = 0
    for c in cues:
        def add(rule, value, limit):
            issues.append(dict(cue=c.i, rule=rule, value=round(value, 6), limit=limit))
        lines = visible(c.text)
        if not "".join(lines).strip():
            add("empty_text", 0, 1)
        if len(lines) > 2:
            add("max_lines", len(lines), 2)
        longest = max(map(len, lines))
        if longest > 42:
            add("max_chars_per_line", longest, 42)
        if cps(c) > 17:
            add("reading_speed", cps(c), 17)
        if c.end - c.start < 1000:
            add("min_duration", (c.end-c.start)/1000, 1)
        if c.end - c.start > 7000:
            add("max_duration", (c.end-c.start)/1000, 7)
        if previous_end > c.start:
            add("overlap", (previous_end-c.start)/1000, 0)
        previous_end = max(previous_end, c.end)
    return issues
