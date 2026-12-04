"""After the cut: where to listen first, and the checks that used to be done by ear.

A beginner doesn't know which of a few hundred cuts to listen to. `listen_points` lists the places
most likely to sound wrong, in the edit's own time: content cuts (a passage taken out), cut edges
still in audible sound, the joins around inserted clips and after a cold open, and whatever the
checks below found. report.md shows them under "Listen to these first".

The checks:
- `eaten_words`: a word of the clean transcript that a pause cut took out (fillers and content
  cuts are meant to remove words; pause cuts are not).
- `short_leftovers`: a scrap of under 0.8 s left between a content cut and the next cut, usually
  half a word or a breath that sounds like a stutter.
- `uncovered_speech`: speech (voice detection) in the edit with no subtitle on screen.
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .cuts import KeepRange, TimeMap, merge_intervals, subtract_intervals

Interval = Tuple[float, float]
SHORT_LEFTOVER = 0.8      # s: a kept scrap shorter than this next to a content cut
EATEN_SHARE = 0.5         # a word counts as cut when this share of it, and
EATEN_MIN = 0.15          # at least this many seconds, fall inside a pause cut
UNCOVERED_MIN = 1.5       # s of speech without a subtitle before it is listed
MAX_POINTS = 15           # listed in report.md; the rest stay in report.json


def clock(t: float) -> str:
    """Edit time as m:ss.s (to the tenth: a cut is easier to find than with whole seconds)."""
    m, s = divmod(max(t, 0.0), 60)
    return f"{int(m)}:{s:04.1f}"


def _overlap(a: Interval, spans: Sequence[Interval]) -> float:
    return sum(max(0.0, min(a[1], y) - max(a[0], x)) for x, y in spans)


def eaten_words(words: Sequence[dict], cuts: Sequence[Interval], meant: Sequence[Interval]) -> List[dict]:
    """Clean-transcript words that a cut took out though no filler or content cut asked for it."""
    pause_cuts = subtract_intervals(merge_intervals(cuts), merge_intervals(meant))
    out = []
    for w in words:
        s, e = float(w["s"]), float(w["e"])
        if e - s <= 0 or not w["w"].strip():
            continue
        o = _overlap((s, e), pause_cuts)
        if o >= EATEN_MIN and o >= EATEN_SHARE * (e - s):
            out.append({"word": w["w"].strip(), "start": round(s, 2), "end": round(e, 2), "cut_seconds": round(o, 2)})
    return out


def short_leftovers(keeps: Sequence[KeepRange], content: Sequence[Interval]) -> List[KeepRange]:
    """Keep ranges under SHORT_LEFTOVER s with a content cut right before or after them."""
    src = sorted((k for k in keeps if not k.media), key=lambda k: k.src_start)
    out = []
    for i, k in enumerate(src):
        if k.dur >= SHORT_LEFTOVER:
            continue
        before = (src[i - 1].src_end if i else 0.0, k.src_start)
        after = (k.src_end, src[i + 1].src_start if i + 1 < len(src) else k.src_end)
        if any(_overlap(g, content) > 0 for g in (before, after) if g[1] > g[0]):
            out.append(k)
    return out


def uncovered_speech(vad: Sequence[Interval], tmap: TimeMap, speed: float,
                     cues: Sequence[Tuple[float, float]]) -> List[Interval]:
    """Stretches of the edit (its own time) where the voice detector hears speech and no subtitle
    is on screen, UNCOVERED_MIN s or longer."""
    speech = merge_intervals([(x / speed, y / speed) for a, b in vad for x, y in tmap.spans(a, b)], join_gap=0.3)
    bare = subtract_intervals(speech, merge_intervals(cues, join_gap=0.3))
    return [(round(a, 2), round(b, 2)) for a, b in merge_intervals(bare, join_gap=0.3) if b - a >= UNCOVERED_MIN]


def listen_points(*, tmap: TimeMap, speed: float, keeps: Sequence[KeepRange], cuts: Sequence[Interval],
                  content: Sequence[Interval], loud=None, hook_seconds: Optional[float] = None,
                  eaten: Sequence[dict] = (), leftovers: Sequence[KeepRange] = (),
                  uncovered: Sequence[Interval] = ()) -> List[dict]:
    """Places to listen to first, in edit time (after --speed), most important first, then by time."""
    pts = []

    def add(t, rank, why):
        pts.append({"t": round(t, 2), "rank": rank, "why": why})

    def at(src_t):
        return tmap.to_timeline(src_t) / speed

    for w in eaten:
        add(at(w["start"]), 0, f"a pause cut took out the word \"{w['word']}\" ({w['cut_seconds']}s of it)")
    for k in leftovers:
        add(k.tl_start / speed, 1, f"a {k.dur:.2f}s scrap is left next to a content cut: half a word or a breath?")
    for a, b in content:
        add(at(a), 2, f"content cut: {b - a:.1f}s taken out here (does the sentence still follow?)")
    if loud is not None:
        from .edges import AUDIBLE_DB
        for a, b in cuts:
            if loud.kept_side(a, after=False) >= -AUDIBLE_DB or loud.kept_side(b, after=True) >= -AUDIBLE_DB:
                add(at(a), 3, "this cut's edge is in audible sound (a clipped syllable or a click?)")
    for k in keeps:
        if k.media:
            add(k.tl_start / speed, 4, "an inserted clip starts")
            add(k.tl_end / speed, 4, "back from the inserted clip")
    if hook_seconds:
        add(hook_seconds / speed, 4, "the cold open ends and the video starts")
    for a, b in uncovered:
        add(a, 5, f"{b - a:.1f}s of speech without a subtitle (missed words, or laughter or music?)")
    pts.sort(key=lambda p: (p["rank"], p["t"]))
    seen: List[dict] = []
    for p in pts:  # one point per moment: the most important reason wins
        if not any(abs(p["t"] - q["t"]) < 1.0 for q in seen):
            seen.append(p)
    return seen
