"""Subtitle cues: build from word timestamps, remap onto the edited timeline, write SRT/ASS."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict, replace
from typing import List, Optional, Sequence

from .cuts import TimeMap

STRONG_END = tuple("。！？!?…")
_ABBREV_RE = re.compile(r"^(?:[A-Za-z]\.)+$|^(?:mr|mrs|ms|dr|st|vs|etc|jr|sr|no)\.$", re.I)


def _ends_sentence(word: str) -> bool:
    """True for words like "planned." / "好。" / "right?" — but not "U.S." or "Mr."."""
    if word.endswith(STRONG_END):
        return True
    return word.endswith(".") and not word.endswith("..") and not _ABBREV_RE.match(word)
WEAK_END = tuple("，、,；;：:")
TRAILING_STRIP = "，。、；：,.;: "

# Whisper hallucinations that commonly appear in silence / music.
HALLUCINATION_PATTERNS = [
    r"字幕(由|提供|製作|制作)", r"Amara\.org", r"请不吝点赞", r"訂閱", r"订阅.*(转发|打赏)",
    r"^(谢谢|謝謝)(观看|觀看|大家)[。!！]*$", r"^[Tt]hanks? (you )?for watching", r"^[Ss]ubtitles? by",
    r"明镜与点点", r"^\W*$",
]
_HALLU_RE = re.compile("|".join(HALLUCINATION_PATTERNS))


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF) or (0xF900 <= o <= 0xFAFF) \
        or (0x20000 <= o <= 0x2A6DF)


def visual_units(text: str) -> float:
    """Approximate rendered width: CJK = 1, everything else = 0.5."""
    return sum(1.0 if is_cjk(c) or 0x3000 <= ord(c) <= 0x303F or 0xFF00 <= ord(c) <= 0xFFEF else 0.5
               for c in text)


def cjk_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha() or is_cjk(c)]
    if not letters:
        return 0.0
    return sum(1 for c in letters if is_cjk(c)) / len(letters)


def detect_cue_lang(text: str) -> str:
    return "zh" if cjk_ratio(text) >= 0.3 else "en"


_t2s = None


def to_simplified(text: str) -> str:
    global _t2s
    if _t2s is None:
        try:
            from opencc import OpenCC  # opencc-python-reimplemented
            _t2s = OpenCC("t2s")
        except Exception:
            _t2s = False
    return _t2s.convert(text) if _t2s else text


def clean_text(text: str, lang: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if lang == "zh":
        t = to_simplified(t)
        # no space between two CJK characters
        t = re.sub(r"(?<=[\u4e00-\u9fff，。！？、])\s+(?=[\u4e00-\u9fff，。！？、])", "", t)
        t = re.sub(r"(?<=[，。！？、；：])\s+", "", t)
        t = t.rstrip(TRAILING_STRIP)
    else:
        t = t.rstrip(",;: ")
    return t


@dataclass
class Cue:
    id: int
    start: float          # source seconds
    end: float
    lang: str             # language of the spoken text: zh / en
    text: str             # spoken text (cleaned)
    translation: str = ""
    tl_start: Optional[float] = None  # edited timeline seconds
    tl_end: Optional[float] = None
    sentence: str = ""                # the whole sentence's translation, when it was split over several cues

    @property
    def zh(self) -> str:
        return self.text if self.lang == "zh" else self.translation

    @property
    def en(self) -> str:
        return self.text if self.lang == "en" else self.translation

    def to_dict(self):
        return asdict(self)


@dataclass
class CueSettings:
    max_units: float = 20.0     # ~20 CJK chars per cue
    soft_units: float = 12.0    # break at a comma once we're past this
    latin_scale: float = 1.6    # English cues may be longer (~64 chars): the English line is
                                # rendered smaller, and fewer mid-sentence splits help translation
    max_gap: float = 0.6        # break when words are this far apart
    max_dur: float = 7.0
    min_dur: float = 0.8
    hold: float = 0.25          # keep text on screen a bit after the last word
    merge_gap: float = 2.0      # max pause across which a one/two-word scrap joins a neighbour
                                # (pause removal shortens such gaps on the timeline anyway)


def _merge_fragments(groups, cs, units, scale):
    """Fold one- or two-word scraps ("man.", "All", "though?") into a neighbouring cue: on their own
    they flash by and can't be translated sensibly. Merges into the previous cue if that one doesn't
    end a sentence, otherwise into the next one; only across short gaps, up to 1.3x the size limit."""
    def tiny(g):
        return len(g) <= 2 and units(g) < 5

    def fits(a, b):
        return (b[0]["s"] - a[-1]["e"] <= cs.merge_gap and b[-1]["e"] - a[0]["s"] <= cs.max_dur * 1.5
                and units(a + b) <= cs.max_units * scale(a + b) * 1.3)

    out = []
    for g in groups:
        if out and tiny(g) and not _ends_sentence(out[-1][-1]["w"].strip()) and fits(out[-1], g):
            out[-1] = out[-1] + g
        else:
            out.append(g)
    res = []
    i = 0
    while i < len(out):
        g = out[i]
        if tiny(g) and i + 1 < len(out) and fits(g, out[i + 1]):
            out[i + 1] = g + out[i + 1]
        else:
            res.append(g)
        i += 1
    return res


def _word_starts(ws: Sequence[dict]) -> set:
    """Indexes into ws where a word begins (Chinese words found with jieba): Whisper gives Chinese
    one character at a time, and a line shouldn't end in the middle of 经济."""
    text = "".join(w["w"] for w in ws)
    if cjk_ratio(text) < 0.3:
        return set(range(len(ws) + 1))
    from .translate import _tokens
    bounds, pos = {0, len(text)}, 0
    for t in _tokens(text, "zh"):
        pos += len(t)
        bounds.add(pos)
    out, pos = {0}, 0
    for i, w in enumerate(ws):
        pos += len(w["w"])
        if pos in bounds:
            out.add(i + 1)
    return out


LEANS_ON_NEXT = set("是的在和就把被对让给跟与也都还又要很最")   # a Chinese line shouldn't end on these
LEANS_ON_PREV = set("的了吗呢吧着过")                         # nor start with these


def _best_break(ws: Sequence[dict], units, min_units: float) -> int:
    """Where to end a line that has grown too long (ws ends with the word that didn't fit): after
    punctuation or at the longest pause, never inside a word, and not leaving a stub of a line."""
    starts = _word_starts(ws)
    best, score = len(ws) - 1, -1.0
    for i in range(1, len(ws)):
        if i not in starts or units(ws[:i]) < min_units:
            continue
        tail = ws[i - 1]["w"].strip()
        sc = max(0.0, ws[i]["s"] - ws[i - 1]["e"]) + (1.0 if _ends_sentence(tail) else 0.6 if tail.endswith(WEAK_END) else 0.0)
        if tail[-1:] in LEANS_ON_NEXT or ws[i]["w"].strip()[:1] in LEANS_ON_PREV:
            sc -= 0.3   # "什么是 / 美的问题", "经历了经济 / 的腾飞"
        if sc >= score:   # ties go to the later place: a fuller first line
            best, score = i, sc
    return best


def build_cues(words: Sequence[dict], cs: CueSettings = CueSettings()) -> List[Cue]:
    groups: List[List[dict]] = []
    cur: List[dict] = []
    soft = min(cs.soft_units, 0.7 * cs.max_units)   # short lines (vertical video) break at commas sooner

    def units(ws):
        return visual_units("".join(w["w"] for w in ws).strip())

    def scale(ws):
        return 1.0 if cjk_ratio("".join(w["w"] for w in ws)) >= 0.3 else cs.latin_scale

    for w in words:
        if not w["w"].strip():
            continue
        if cur:
            gap = w["s"] - cur[-1]["e"]
            too_long = units(cur + [w]) > cs.max_units * scale(cur + [w])
            too_slow = w["e"] - cur[0]["s"] > cs.max_dur
            if gap > cs.max_gap or too_slow:
                groups.append(cur)
                cur = []
            elif too_long:
                k = _best_break(cur + [w], units, 0.25 * cs.max_units * scale(cur))
                groups.append(cur[:k])
                cur = cur[k:]
        cur.append(w)
        tail = w["w"].strip()
        u = units(cur)
        if _ends_sentence(tail) and u >= 4:
            groups.append(cur)
            cur = []
        elif tail.endswith(WEAK_END) and u >= soft * scale(cur):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    groups = _merge_fragments(groups, cs, units, scale)

    cues: List[Cue] = []
    for g in groups:
        raw = "".join(w["w"] for w in g)
        lang = detect_cue_lang(raw)
        text = clean_text(raw, lang)
        if not text or _HALLU_RE.search(text):
            continue
        cues.append(Cue(id=len(cues) + 1, start=float(g[0]["s"]), end=float(g[-1]["e"]), lang=lang, text=text))

    # timing polish: hold + minimum duration, never overlapping the next cue
    for i, c in enumerate(cues):
        nxt = cues[i + 1].start if i + 1 < len(cues) else c.end + 10
        c.end = min(max(c.end + cs.hold, c.start + cs.min_dur), nxt - 0.04)
        c.end = max(c.end, c.start + 0.2)
    return cues


def remap(cues: Sequence[Cue], tmap: TimeMap, min_dur: float = 0.3) -> List[Cue]:
    out: List[Cue] = []
    for c in cues:
        # a line inside a cold-open hook (--hook) plays twice in teaser mode: once per place
        places = [(a, b) for a, b in tmap.spans(c.start, c.end) if b - a >= 0.05]
        for n, (a, b) in enumerate(places):
            d = c if n == 0 else replace(c)
            d.tl_start, d.tl_end = a, b
            out.append(d)
    out.sort(key=lambda c: c.tl_start)
    # resolve tiny overlaps created by snapping, enforce min duration where room allows
    for i, c in enumerate(out):
        nxt = out[i + 1].tl_start if i + 1 < len(out) else c.tl_end + 10
        if c.tl_end - c.tl_start < min_dur:
            c.tl_end = min(c.tl_start + min_dur, nxt - 0.02)
        if c.tl_end > nxt - 0.02:
            c.tl_end = max(nxt - 0.02, c.tl_start + 0.1)
    return out


def _zh_lines(text: str, max_units: float) -> List[str]:
    """A Chinese sentence in lines of at most max_units: clauses (split at punctuation) joined while
    they fit; a clause too long for one line split into equal parts between jieba words, not before
    的/了 or after 是/的/就 (the same rules as build_cues)."""
    import math
    from .translate import _tokens
    clauses, cur = [], ""
    for t in _tokens(text, "zh"):
        cur += t
        if t.strip()[-1:] in "，。！？、；：,;:!?":
            clauses.append(cur)
            cur = ""
    if cur.strip():
        clauses.append(cur)
    lines: List[str] = []
    for cl in clauses:
        if lines and visual_units(lines[-1] + cl) <= max_units and lines[-1].strip()[-1:] not in "。！？!?":
            lines[-1] += cl
            continue
        u = visual_units(cl)
        if u <= max_units:
            lines.append(cl)
            continue
        toks = [t for t in _tokens(cl, "zh") if t]
        pos = [0.0]
        for t in toks:
            pos.append(pos[-1] + visual_units(t))
        k, start = math.ceil(u / max_units), 0
        for j in range(1, k):
            target = u * j / k

            def cost(i):
                a_, b_ = toks[i - 1].strip(), toks[i].strip()
                lean = (a_[-1:] in LEANS_ON_NEXT) + (b_[:1] in LEANS_ON_PREV)
                return abs(pos[i] - target) + 4.0 * lean + (100 if pos[i] - pos[start] > max_units else 0)
            i = min(range(start + 1, len(toks)), key=cost, default=None)
            if i is None:
                break
            lines.append("".join(toks[start:i]))
            start = i
        lines.append("".join(toks[start:]))
    out = [x.strip().rstrip("，、；：,;:") for x in lines]
    return [x for x in out if x]


def reflow_translation(cues: Sequence[Cue], max_units: float) -> List[Cue]:
    """Chinese-only subtitles for a talk in another language: each sentence's translation in its own
    lines, instead of cut where the spoken lines happen to break ("我打电话给特拉维斯 / 县的书记员").
    The sentence keeps its time span; its lines share it by length, snapped to the spoken line
    boundaries when one is near. Cues spoken in Chinese pass through unchanged."""
    out: List[Cue] = []
    groups: List[List[Cue]] = []
    for c in cues:   # one group per translated sentence (cues that share it, one after another)
        prev = groups[-1][-1] if groups else None
        if (prev is not None and c.sentence and c.sentence == prev.sentence and c.lang == prev.lang
                and c.start >= prev.start and c.tl_start - prev.tl_end < 1.0):
            groups[-1].append(c)
        else:
            groups.append([c])
    bare = lambda t: re.sub(r"[\s，。！？、；：,;:!?.…]", "", t)  # noqa: E731
    for g in groups:
        if g[0].lang == "zh" or not any(c.translation for c in g):
            out += [replace(c) for c in g]
            continue
        pieces = []
        for c in g:
            if c.translation and (not pieces or c.translation != pieces[-1]):   # a short sentence shown whole on each line
                pieces.append(c.translation.strip())
        # the sentence as translated, unless someone has since corrected a line's text (cues.json)
        text = g[0].sentence if g[0].sentence and bare(g[0].sentence) == bare("".join(pieces)) else "".join(pieces)
        lines = _zh_lines(text, max_units)
        a, b = g[0].tl_start, g[-1].tl_end
        joins = [c.tl_end for c in g[:-1]]
        total = sum(visual_units(x) for x in lines) or 1.0
        t, acc = a, 0.0
        for i, line in enumerate(lines):
            acc += visual_units(line)
            e = b if i == len(lines) - 1 else a + (b - a) * acc / total
            near = [j for j in joins if abs(j - e) < 0.35]
            if near and i < len(lines) - 1:
                e = min(near, key=lambda j: abs(j - e))
            e = max(e, t + 0.3)
            out.append(Cue(id=0, start=g[0].start, end=g[-1].end, lang="en", text=" ".join(c.text for c in g),
                           translation=line, tl_start=round(t, 3), tl_end=round(min(e, b) if i < len(lines) - 1 else b, 3)))
            t = out[-1].tl_end + 0.0
    for i, c in enumerate(out):
        c.id = i + 1
    return out


# ---------- writers ----------

def _srt_ts(t: float) -> str:
    t = max(t, 0.0)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(path: str, cues: Sequence[Cue], which: str, timeline: bool = True, order=("zh", "en")) -> int:
    """which: 'zh' | 'en' | 'bi' | 'src'; order: which language comes first in 'bi'"""
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for c in cues:
            if which == "zh":
                txt = c.zh
            elif which == "en":
                txt = c.en
            elif which == "src":
                txt = c.text
            else:
                txt = "\n".join(x for x in (c.zh if o == "zh" else c.en for o in order) if x)
            if not txt:
                continue
            a, b = (c.tl_start, c.tl_end) if timeline else (c.start, c.end)
            n += 1
            f.write(f"{n}\n{_srt_ts(a)} --> {_srt_ts(b)}\n{txt}\n\n")
    return n


def _ass_ts(t: float) -> str:
    cs = int(round(max(t, 0.0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(t: str) -> str:
    return t.replace("\\", "＼").replace("{", "（").replace("}", "）").replace("\n", " ")


# Subtitle looks (--sub-style). Sizes are pixels on a 1080-pixel short side; "h" for horizontal video,
# "v" for vertical. max_chars is the default --max-chars: Chinese characters that fit on one line at
# that size between the margins, so a line doesn't wrap into three.
#   outline  white with a thin black outline: neutral, works on most pictures (the default)
#   box      white on a dark translucent box: for busy or bright pictures, where an outline gets lost
#   bold     bigger, bold, thick outline: the short-video look, for a phone held at arm's length
SUB_STYLES = {
    "outline": {"main": {"h": 54, "v": 54}, "second": {"h": 38, "v": 46}, "bold": 0, "border": 1,
                "outline": 3, "shadow": 1, "box": "&H64000000", "max_chars": {"h": 20, "v": 16}},
    "box": {"main": {"h": 50, "v": 52}, "second": {"h": 36, "v": 42}, "bold": 0, "border": 3,
            "outline": 10, "shadow": 0, "box": "&H50000000", "max_chars": {"h": 20, "v": 15}},
    "bold": {"main": {"h": 62, "v": 66}, "second": {"h": 40, "v": 48}, "bold": 1, "border": 1,
             "outline": 5, "shadow": 2, "box": "&H80000000", "max_chars": {"h": 18, "v": 12}},
}


def sub_style_max_chars(style: str, vertical: bool) -> float:
    return float(SUB_STYLES[style]["max_chars"]["v" if vertical else "h"])


def write_ass(path: str, cues: Sequence[Cue], width: int, height: int, font: str,
              order=("zh", "en"), cards: Sequence[dict] = (), style: str = "outline") -> None:
    # Sizes scale with the short side: a 1080x1920 vertical video gets the same type size as a 1920x1080
    # one, not 1.8x (which fit 8 Chinese characters on a line). On a vertical video the lines sit at chest
    # height (bottom edge at about y 1540 of 1920), clear of the caption and buttons that short-video apps
    # draw over the lower part and the right edge.
    k = min(width, height) / 1080.0
    vertical = height > width
    st, o = SUB_STYLES[style], "v" if vertical else "h"
    fs_main, fs_sub = round(st["main"][o] * k), round(st["second"][o] * k)
    outline = max(2, round(st["outline"] * k))
    margin_v = round(380 * height / 1920) if vertical else round(48 * k)
    margin_l, margin_r = (round(60 * k), round(150 * k)) if vertical else (round(80 * k), round(80 * k))
    # border 3 is a box behind each line: libass fills it with OutlineColour, and Outline is its padding
    edge = st["box"] if st["border"] == 3 else "&H00000000"
    bold = -1 if st["bold"] else 0
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Bi,{font},{fs_main},&H00FFFFFF,&H000000FF,{edge},{st["box"]},{bold},0,0,0,100,100,0,0,{st["border"]},{outline},{st["shadow"]},2,{margin_l},{margin_r},{margin_v},1
Style: Card,{font},{round(34*k)},&H00FFFFFF,&H000000FF,&H60000000,&H60000000,0,0,0,0,100,100,0,0,3,{round(14*k)},0,9,{round(60*k)},{round(60*k)},{round(60*k)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(header)
        for c in cues:
            parts = []
            for i, which in enumerate(order):
                t = c.zh if which == "zh" else c.en
                if not t:
                    continue
                t = _ass_escape(t)
                if i == 0:
                    parts.append(t)
                else:
                    parts.append("{\\fs%d\\c&H00E6E6E6&}%s" % (fs_sub, t))
            if not parts:
                continue
            body = "\\N".join(parts)
            f.write("Dialogue: 0,%s,%s,Bi,,0,0,0,,%s\n" % (_ass_ts(c.tl_start), _ass_ts(c.tl_end), body))
        for cd in cards:
            text = "{\\b1}%s{\\b0}" % _ass_escape(cd["title"])
            if cd["text"]:
                text += "\\N{\\fs%d}%s" % (round(28 * k), _ass_escape(cd["text"]))
            f.write("Dialogue: 1,%s,%s,Card,,%d,0,0,,%s\n" % (_ass_ts(cd["tl_start"]), _ass_ts(cd["tl_end"]),
                                                             round(width * 0.58), text))
