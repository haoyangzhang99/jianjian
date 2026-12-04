"""A scripted solo talk (口播): the speaker marks a transcript, jianjian cuts from what they kept.

All files live in one folder, `<video>_talk/` next to the recording:

    jianjian talk transcript VIDEO   words.json (transcribed stretch by stretch) and transcript.md,
                                     one line per sentence or false start, plus transcript.orig.md
    (the agent flags the lines, copies the file over transcript.orig.md, the speaker deletes lines)
    jianjian talk diff DIR           what the speaker deleted, changed and wrote
    jianjian talk plan DIR           plan.json: a drop for each run of deleted lines; edits inside a
                                     line and re-recorded clips go under "todo" for the agent
    jianjian talk assemble DIR       assembled.mov: the takes dropped, clips swapped in, cut on the
                                     level envelope (refuses while "todo" isn't empty)
    jianjian talk verify DIR         transcribes assembled.mov and compares it word by word with the
                                     lines that were kept; differences near a cut come first

Whole-file Whisper can drop a retake that follows a long pause (one word stretched over seconds,
the repeated sentence missing), which hides exactly the takes the speaker wants removed; each
stretch of speech is therefore transcribed on its own. Word times are only hints for where a take
starts: cut points come from the level envelope (envelope.py).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import unicodedata
from typing import Dict, List, Optional, Tuple

from .envelope import (HOP, SR, envelope, load_audio, offset_before, onset_after, quiet, speech_level,
                       speech_runs, threshold)
from .job import changed, fingerprint
from .util import find_ffmpeg, log

LINE = re.compile(r"^L(\d+) \[(\d+):(\d+)\] ?(.*)$")
FLAGS = "🔁✅❓⚠️〰*"
END = (".", "?", "!", "。", "？", "！", "…")
TAIL, LEAD = 0.30, 0.22  # most silence kept after the last wanted word / before the next one
NEAR_CUT = 1.0           # s: a difference this close to a cut is listed first by verify

HEAD_ZH = """# 逐字稿（待你标注）

## 怎么改

- 每行是你实际说的一句（或半句），`[分:秒]` 是原片时间。**不要的行整行删掉**，我按剩下的行剪。
- 只想去掉一行里的几个词，直接把那几个词删掉就行。
- 读错又没有重读的句子，可以补录一小段，把文件路径写在那一行下面。
- `L001` 这种行号请保留。`>` 开头的是备注，删不删都行。

| 标记 | 意思 |
|---|---|
| 🔁 | 重读里被放弃的一遍或半句，建议删 |
| ✅ | 重读里完整的一遍，建议留 |
| ❓ | 两遍都完整，你选一遍 |
| ⚠️ | 读错了词或数字，而且没有重读可以替换，需要你决定 |
| 〰️ | 和稿子有小出入，意思没变，建议留 |
| 无标记 | 和稿子一致 |

---

"""
HEAD_EN = """# Transcript to mark

## How to edit

- Each line is one sentence (or false start) as you said it; `[m:ss]` is the time in the recording.
  **Delete the whole line** for anything you don't want. I cut from the lines that remain.
- To drop a few words inside a line, just delete those words.
- For a misread sentence with no good retake, record it again and write the file's path under the line.
- Keep the `L001` numbers. Lines starting with `>` are notes; keep or delete them as you like.

| Mark | Meaning |
|---|---|
| 🔁 | an abandoned take or false start: suggest deleting |
| ✅ | the complete take of a retake: suggest keeping |
| ❓ | two complete takes: pick one |
| ⚠️ | a wrong word or number with no retake to replace it: your call |
| 〰️ | a small difference from the script, same meaning: suggest keeping |
| none | matches the script |

---

"""


# --- text ---------------------------------------------------------------------------------------

def is_cjk(ch: str) -> bool:
    return "　" <= ch <= "鿿" or "豈" <= ch <= "﫿" or "＀" <= ch <= "￯"


def join_words(ws: List[str]) -> str:
    """Words -> text: a space between two Latin words, none next to Chinese."""
    out = ""
    for w in ws:
        w = w.strip()
        if not w:
            continue
        if out and not (is_cjk(out[-1]) or is_cjk(w[0])):
            out += " "
        out += w
    return out


def norm_chars(text: str) -> str:
    """Letters and digits only, lower case: what two transcripts are compared on."""
    return "".join(c.lower() for c in text if unicodedata.category(c)[0] in "LN")


def lines_from_words(words: List[dict], pause: float = 0.7) -> List[dict]:
    """[{"s", "e", "i", "j", "text"}]: a new line after sentence punctuation or a pause."""
    out, start = [], 0
    for k, w in enumerate(words):
        nxt = words[k + 1] if k + 1 < len(words) else None
        if nxt is None or w["w"].rstrip().endswith(END) or nxt["s"] - w["e"] >= pause:
            seg = words[start:k + 1]
            out.append({"s": seg[0]["s"], "e": seg[-1]["e"], "i": start, "j": k,
                        "text": join_words([x["w"] for x in seg])})
            start = k + 1
    return out


def clock(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def render_transcript(lines: List[dict], english: bool = False) -> str:
    body = "\n\n".join(f"L{n:03d} [{clock(x['s'])}] {x['text']}" for n, x in enumerate(lines, 1))
    return (HEAD_EN if english else HEAD_ZH) + body + "\n"


def parse(text: str) -> Tuple[List[dict], set]:
    """Lines in file order: [{"n", "t", "text"}] (flags removed), and the set of raw lines."""
    out = []
    for raw in text.splitlines():
        m = LINE.match(raw)
        if m:
            clean = m.group(4).translate({ord(c): None for c in FLAGS}).replace("️", "").strip()
            out.append({"n": int(m.group(1)), "t": int(m.group(2)) * 60 + int(m.group(3)), "text": clean})
    return out, set(text.splitlines())


def diff(orig_text: str, edited_text: str) -> dict:
    """What the speaker did: deleted lines, lines changed inside, and anything they wrote."""
    o, oraw = parse(orig_text)
    e, _ = parse(edited_text)
    on = {x["n"]: x for x in o}
    en = {x["n"]: x for x in e}
    deleted = [{"line": x["n"], "t": x["t"], "text": x["text"]} for x in o if x["n"] not in en]
    changed_ = []
    for x in e:
        if x["n"] in on and norm_chars(on[x["n"]]["text"]) != norm_chars(x["text"]):
            changed_.append({"line": x["n"], "t": x["t"], "before": on[x["n"]]["text"], "after": x["text"]})
    notes, last = [], None
    for raw in edited_text.splitlines():
        m = LINE.match(raw)
        if m:
            last = int(m.group(1))
        elif raw.strip() and raw not in oraw:
            notes.append({"after_line": last, "text": raw.strip()})
    return {"deleted": deleted, "changed": changed_, "notes": notes, "kept": len(e), "of": len(o)}


# --- aligning text to words ---------------------------------------------------------------------

def _char_index(words: List[dict]) -> Tuple[str, List[int]]:
    """All words as one normalised string, and the word each character belongs to."""
    chars, owner = [], []
    for k, w in enumerate(words):
        c = norm_chars(w["w"])
        chars.append(c)
        owner += [k] * len(c)
    return "".join(chars), owner


def align(texts: List[str], words: List[dict]) -> Tuple[List[Optional[Tuple[int, int]]], List[Dict[int, int]]]:
    """Map pieces of text (in order) onto the words: for each piece, its (first, last) word, or None
    when nothing matched; and for each piece, {char index in the piece: word}. Robust to lines
    the agent split, merged or corrected, since the match is on the characters."""
    W, owner = _char_index(words)
    pieces = [norm_chars(t) for t in texts]
    L = "".join(pieces)
    starts, pos = [], 0
    for p in pieces:
        starts.append(pos)
        pos += len(p)
    where = {}
    for a, b, size in difflib.SequenceMatcher(None, L, W, autojunk=False).get_matching_blocks():
        for d in range(size):
            where[a + d] = owner[b + d]
    spans, maps = [], []
    for p, s0 in zip(pieces, starts):
        m = {c: where[s0 + c] for c in range(len(p)) if s0 + c in where}
        maps.append(m)
        spans.append((min(m.values()), max(m.values())) if m else None)
    return spans, maps


def removed_words(before: str, after: str, cmap: Dict[int, int], share: float = 0.6) -> List[List[int]]:
    """Runs of words the speaker deleted inside a line: a word counts when `share` of its characters
    are gone. cmap: {char index in the normalised line: word}."""
    b, a = norm_chars(before), norm_chars(after)
    gone = set()
    for tag, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, b, a, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            gone.update(range(i1, i2))
    total, lost = {}, {}
    for c, w in cmap.items():
        total[w] = total.get(w, 0) + 1
        if c in gone:
            lost[w] = lost.get(w, 0) + 1
    ws = sorted(w for w in total if lost.get(w, 0) >= share * total[w])
    runs: List[List[int]] = []
    for w in ws:
        if runs and w == runs[-1][-1] + 1:
            runs[-1].append(w)
        else:
            runs.append([w])
    return runs


# --- the plan -----------------------------------------------------------------------------------

def clip_path(note: str, base: str) -> Optional[str]:
    """A note that names an existing media file (a re-recorded sentence)."""
    t = note.strip().strip("`'\"").lstrip(">").strip()
    for cand in (t, os.path.expanduser(t), os.path.join(base, t)):
        if cand and os.path.isfile(cand) and os.path.splitext(cand)[1].lower() in (
                ".mov", ".mp4", ".m4a", ".wav", ".mp3", ".aac", ".m4v"):
            return os.path.abspath(cand)
    return None


def draft_plan(orig_text: str, edited_text: str, words: List[dict], duration: float, source: str,
               base: str, clip_speech=None) -> dict:
    """plan.json from the speaker's edit. `ops` are safe to assemble (whole lines dropped); `todo`
    holds what needs a decision: words deleted inside a line (no pause may surround them) and
    re-recorded clips (check which line a clip replaces: one clip can hold several sentences)."""
    o, _ = parse(orig_text)
    d = diff(orig_text, edited_text)
    spans, maps = align([x["text"] for x in o], words)
    gone = {x["line"] for x in d["deleted"]}
    ops, todo = [], []

    def next_start(k):
        """Start of the next kept line with words after line index k, or the end."""
        for m in range(k + 1, len(o)):
            if o[m]["n"] not in gone and spans[m]:
                return words[spans[m][0]]["s"], o[m]["n"]
        return duration, None

    k = 0
    while k < len(o):
        if o[k]["n"] not in gone:
            k += 1
            continue
        run = [k]
        while k + 1 < len(o) and o[k + 1]["n"] in gone:
            k += 1
            run.append(k)
        have = [spans[m] for m in run if spans[m]]
        if not have:
            todo.append({"lines": [f"L{o[m]['n']:03d}" for m in run],
                         "note": "deleted, but no words matched these lines: find their times by hand"})
        else:
            end, nxt = next_start(k)
            ops.append({"drop": [round(words[have[0][0]]["s"], 3), round(end, 3)],
                        "lines": [f"L{o[m]['n']:03d}" for m in run],
                        "note": "deleted " + ", ".join(f"L{o[m]['n']:03d}" for m in run)
                                + (f" (up to L{nxt:03d})" if nxt else " (to the end)")})
        k += 1
    idx = {x["n"]: m for m, x in enumerate(o)}
    for c in d["changed"]:
        m = idx[c["line"]]
        for run in removed_words(c["before"], c["after"], maps[m]):
            a, b = run[0], run[-1]
            todo.append({"lines": [f"L{c['line']:03d}"],
                         "words": join_words([words[w]["w"] for w in run]),
                         "suggest": {"cut": [round(words[a]["s"] - 0.04, 3), round(words[b]["e"] - 0.02, 3)]},
                         "note": "words deleted inside the line: an exact `cut` on the word times (a `drop` snaps "
                                 "to the dip between the word's own syllables and leaves half of it); run "
                                 "`jianjian talk verify` after, and keep the words if no cut comes out clean"})
    for n in d["notes"]:
        p = clip_path(n["text"], base)
        line = n["after_line"]
        if p and line in idx and spans[idx[line]]:
            m = idx[line]
            end, _ = next_start(m)
            say = clip_speech(p) if clip_speech else None
            todo.append({"lines": [f"L{line:03d}"],
                         "suggest": {"drop": [round(words[spans[m][0]]["s"], 3), round(end, 3)], "clip": p,
                                     **({"say": say} if say else {})},
                         "note": "re-recorded clip: transcribe it, check which line(s) it replaces, set `say` to "
                                 "about where its sentence starts and ends, then move the op into ops"})
        else:
            todo.append({"lines": [f"L{line:03d}"] if line else [], "note": f"the speaker wrote: {n['text']}"})
    return {"source": source, "duration": round(duration, 3), "ops": ops, "todo": todo}


# --- assembling ---------------------------------------------------------------------------------

def drop_points(e, thr, a, b):
    """Envelope cut points for dropping [a, b): (cut_start, cut_end, previous speech end, next onset)."""
    if a <= 0.01:
        cs = prev_end = 0.0
    else:
        cs = quiet(e, a - 0.45, a + 0.06)
        prev_end = offset_before(e, cs, thr)
        cs = min(cs, prev_end + TAIL)
    end = (len(e) - 1) * HOP
    if b >= end - 0.05:
        return cs, end + HOP, prev_end, end + HOP
    on = onset_after(e, quiet(e, b - 0.5, b + 0.04), thr)
    ce = max(quiet(e, max(cs, on - 0.45), on), on - LEAD)
    return cs, ce, prev_end, on


def clip_span(e, say):
    """The sentence inside a re-recorded clip, with a little air on both sides."""
    thr = threshold(e)
    on = onset_after(e, quiet(e, max(0, say[0] - 0.6), say[0] + 0.05), thr)
    off = offset_before(e, quiet(e, say[1], say[1] + 0.6), thr)
    return max(0.0, on - LEAD), off + 0.28


def speech_span(path: str) -> List[float]:
    """Where speech starts and ends in a clip (a first guess for `say`)."""
    runs = speech_runs(envelope(load_audio(path)))
    return [round(runs[0][0], 2), round(runs[-1][1], 2)] if runs else []


def plan_segments(ops, e_main, duration, clip_envs, fps):
    """ops -> ([{"src", "s", "e", "gain_db"}], report rows). clip_envs: {path: envelope}."""
    thr = threshold(e_main)
    ref = speech_level(e_main)
    snap = lambda t: round(round(t * fps) / fps, 5)  # noqa: E731
    segs, rows, cur = [], [], 0.0
    for op in sorted(ops, key=lambda o: (o.get("drop") or o.get("cut"))[0]):
        note = op.get("note", "")
        if "cut" in op:
            cs, ce = op["cut"]
            rows.append(f"cut   {cs:8.2f}-{ce:8.2f} ({ce - cs:5.2f}s) exact  {note}")
        else:
            cs, ce, prev_end, on = drop_points(e_main, thr, *op["drop"])
            rows.append(f"drop  {cs:8.2f}-{ce:8.2f} ({ce - cs:5.1f}s) pause kept {cs - prev_end:.2f}+{on - ce:.2f}s  {note}")
        if cs < cur - 1e-6:
            raise ValueError(f"operations overlap near {cs:.2f}s ({note})")
        if cs > cur:
            segs.append({"src": "source", "s": snap(cur), "e": snap(cs), "gain_db": 0.0})
        if op.get("clip"):
            ec = clip_envs[op["clip"]]
            s, e = clip_span(ec, op["say"])
            gain = round(ref - speech_level(ec), 1)
            segs.append({"src": op["clip"], "s": snap(s), "e": snap(e), "gain_db": gain})
            rows.append(f"      + {os.path.basename(op['clip'])} {s:.2f}-{e:.2f}, {gain:+.1f} dB")
        cur = ce
    if cur < duration:
        segs.append({"src": "source", "s": snap(cur), "e": snap(duration), "gain_db": 0.0})
    return [s for s in segs if s["e"] - s["s"] > 0.5 / fps], rows


def source_fps(path: str) -> int:
    out = subprocess.run([find_ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"([\d.]+) fps", out)
    return round(float(m.group(1))) if m else 30


def encode(segs, source, out, fps, crf=14):
    """One ffmpeg run: each segment is its own seeked input, concatenated, re-encoded once (PCM sound)."""
    from .media import SDR_TAGS, probe, sdr_filter
    cmd, fc = [find_ffmpeg(), "-hide_banner", "-loglevel", "warning", "-stats", "-y"], []
    tonemaps, hdr = {}, False  # an iPhone HDR (HLG) recording is mapped to SDR here, once
    for i, s in enumerate(segs):
        d = s["e"] - s["s"]
        path = source if s["src"] == "source" else s["src"]
        if path not in tonemaps:
            tonemaps[path] = sdr_filter(probe(path))
        tm = tonemaps[path]
        hdr = hdr or bool(tm)
        cmd += ["-ss", f"{s['s']:.5f}", "-t", f"{d:.5f}", "-i", path]
        fc.append(f"[{i}:v]setpts=PTS-STARTPTS,{tm + ',' if tm else ''}fps={fps},format=yuv420p[v{i}]")
        fc.append(f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,volume={s['gain_db']}dB,afade=t=in:d=0.006,"
                  f"afade=t=out:st={d - 0.006:.5f}:d=0.006[a{i}]")
    fc.append("".join(f"[v{i}][a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "fast",
            "-crf", str(crf), "-g", str(fps), *(SDR_TAGS if hdr else []), "-c:a", "pcm_s16le", out]
    subprocess.run(cmd, check=True)
    unrotate(out)


def unrotate(path):
    """FFmpeg's filters turn a phone video's frames upright. If the display matrix still came along,
    players would turn the upright frames again (the person lies on their side): drop it."""
    from .media import stream_details
    if not stream_details(path)["rotation"]:
        return
    tmp = os.path.splitext(path)[0] + ".unrotated" + os.path.splitext(path)[1]
    subprocess.run([find_ffmpeg(), "-v", "error", "-y", "-display_rotation", "0", "-i", path, "-map", "0",
                    "-c", "copy", tmp], check=True)
    os.replace(tmp, path)
    if stream_details(path)["rotation"]:
        raise RuntimeError(f"{path} still carries a rotation tag; check it before cutting")


def assemble(plan: dict, base: str, out: str, crf: int = 14, dry_run: bool = False) -> dict:
    full = lambda f: f if os.path.isabs(f) else os.path.join(base, f)  # noqa: E731
    source = full(plan["source"])
    ops = [dict(op) for op in plan["ops"]]
    for op in ops:
        if op.get("clip"):
            op["clip"] = full(op["clip"])
            if not op.get("say"):
                raise ValueError(f"{op.get('note', 'a clip')}: set `say` (where the sentence is in the clip)")
    audio = load_audio(source)
    clip_envs = {op["clip"]: envelope(load_audio(op["clip"])) for op in ops if op.get("clip")}
    fps = source_fps(source)
    segs, rows = plan_segments(ops, envelope(audio), len(audio) / SR, clip_envs, fps)
    seg_path = os.path.splitext(out)[0] + ".segments.json"
    with open(seg_path, "w", encoding="utf-8") as f:
        json.dump(segs, f, indent=1)
    if not dry_run:
        encode(segs, source, out, fps, crf)
    return {"rows": rows, "segments": len(segs), "seconds": round(sum(s["e"] - s["s"] for s in segs), 2),
            "of": round(len(audio) / SR, 2), "fps": fps, "segments_file": seg_path}


def cut_times(segs: List[dict]) -> List[float]:
    """Where the joins are in the assembled file's time."""
    t, out = 0.0, []
    for s in segs[:-1]:
        t += s["e"] - s["s"]
        out.append(round(t, 3))
    return out


# --- transcription ------------------------------------------------------------------------------

def chunks(runs, max_len=20.0, max_gap=0.6):
    """Join speech runs into chunks of at most `max_len` seconds, never across a gap of `max_gap`."""
    out = []
    for a, b in runs:
        if out and b - out[-1][0] <= max_len and a - out[-1][1] < max_gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def transcribe_by_pause(path: str, lang: Optional[str] = None, model_name: str = "turbo") -> dict:
    """{"runs", "words", "language"}: each stretch of speech transcribed on its own."""
    from faster_whisper import WhisperModel

    from . import asr
    audio = load_audio(path)
    runs = speech_runs(envelope(audio))
    model = WhisperModel(asr.MODEL_ALIASES.get(model_name, model_name), device="cpu", compute_type="int8")
    if not lang:
        kind, _ = asr.pick_prompt(asr.detect_languages(model, audio, n=4))
        lang = kind if kind in ("zh", "en") else None
    words = []
    for c0, c1 in chunks(runs):
        s0, e0 = max(0.0, c0 - 0.25), min(len(audio) / SR, c1 + 0.25)
        segs, _ = model.transcribe(audio[int(s0 * SR):int(e0 * SR)], language=lang, word_timestamps=True,
                                   vad_filter=False, condition_on_previous_text=False, beam_size=5, temperature=0.0)
        for sg in segs:
            for x in sg.words:
                words.append({"w": x.word.strip(), "s": round(float(s0 + x.start), 3),
                              "e": round(float(s0 + x.end), 3), "p": round(float(x.probability), 3)})
    return {"runs": [[round(float(x), 2), round(float(y), 2)] for x, y in runs], "words": words, "language": lang,
            "duration": round(len(audio) / SR, 3)}


def cached_words(path: str, cache: str, lang: Optional[str], model: str = "turbo") -> dict:
    """transcribe_by_pause, kept in `cache` for as long as the file is the same."""
    if os.path.isfile(cache):
        d = json.load(open(cache, encoding="utf-8"))
        if d.get("source") and not changed(d["source"], path) and (not lang or d.get("language") == lang):
            return d
    log(f"transcribing {os.path.basename(path)} stretch by stretch ...")
    d = transcribe_by_pause(path, lang, model)
    d["source"] = fingerprint(path)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    return d


# --- verify -------------------------------------------------------------------------------------

def verify(kept_text: List[str], words: List[dict], cuts: List[float]) -> dict:
    """Compare the lines that were kept with what the assembled file says. Each difference gets
    its time in the assembled file and the distance to the nearest cut."""
    W, owner = _char_index(words)
    E = norm_chars("".join(kept_text))
    sm = difflib.SequenceMatcher(None, E, W, autojunk=False)
    diffs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if j2 > j1:
            ws = sorted(set(owner[j1:j2]))
            t0, t1 = words[ws[0]]["s"], words[ws[-1]]["e"]
            heard = join_words([words[w]["w"] for w in ws])
        else:  # expected words missing: place it between the neighbours
            k = owner[min(j1, len(owner) - 1)] if owner else 0
            t0 = t1 = words[k]["s"] if j1 < len(owner) else (words[-1]["e"] if words else 0.0)
            heard = ""
        near = min((abs(float(c) - float(t)) for c in cuts for t in (t0, t1)), default=None)
        diffs.append({"t": round(float(t0), 2), "kind": tag, "expected": E[i1:i2], "heard": heard,
                      "near_cut": bool(near is not None and near <= NEAR_CUT),
                      "cut_distance": None if near is None else round(near, 2)})
    return {"match": round(sm.ratio(), 3), "differences": diffs}


def kept_lines(edited_text: str) -> List[str]:
    return [x["text"] for x in parse(edited_text)[0]]


# --- the folder ---------------------------------------------------------------------------------

def folder_for(video: str) -> str:
    stem = os.path.splitext(os.path.basename(video))[0]
    return os.path.join(os.path.dirname(os.path.abspath(video)), f"{stem}_talk")


def make_transcript(video: str, folder: str, lang: Optional[str], english: bool, model: str = "turbo") -> dict:
    os.makedirs(folder, exist_ok=True)
    d = cached_words(video, os.path.join(folder, "words.json"), lang, model)
    lines = lines_from_words(d["words"])
    md = os.path.join(folder, "transcript.md")
    if os.path.exists(md):
        raise FileExistsError(f"{md} exists (maybe already marked): move it away to make a new one")
    with open(md, "w", encoding="utf-8") as f:
        f.write(render_transcript(lines, english or d.get("language") == "en"))
    shutil.copyfile(md, os.path.join(folder, "transcript.orig.md"))
    with open(os.path.join(folder, "talk.json"), "w", encoding="utf-8") as f:
        json.dump({"source": os.path.abspath(video), "language": d.get("language"),
                   "duration": d.get("duration")}, f, ensure_ascii=False, indent=1)
    return {"lines": len(lines), "words": len(d["words"]), "transcript": md, "language": d.get("language")}
