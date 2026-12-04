"""Explainer visuals around a finished cut: `jianjian visuals new / build / render`.

The visuals are one HyperFrames page for the whole video. The speaker is the edited MP4 (made
with --no-burn), shown full frame, or cropped into a big or a small window while a scene fills the
rest. Scenes are short HTML pieces whose times are *anchors*: words as spoken, found in the
transcript and mapped through the cut and the speed onto the finished video, so a re-cut moves
them with the words.

    jianjian visuals new <edit folder> [--dir DIR] [--template plain] [--versions en,zh | --subs zh|en|bi|none]
    (write scenes/*.html in DIR, and optionally chapters.tsv)
    jianjian visuals build DIR [--until 30] [--no-assets] [--version en]
    jianjian visuals render DIR [--until 30] [--version en]

Versions: with --versions en,zh one project gives one video per language, the subtitles and the
text on the page both in that language, on the same timing. Text on the page is written once for
all versions: <t en="Three habits" zh="三个习惯"></t>, or any element with lang="en" / lang="zh"
(shown only in that version).

A scene:  <scene id="steps" from="three things" [to="that's all"] spk="small|big|full"> html </scene>
Anchors (from, to, data-at, data-out, data-lit, data-fill, data-draw, data-pop, data-grow,
data-strike): words as spoken, "#2:" in front for the second time they are said, "+0.3" / "-0.2"
behind for an offset, "^" for the scene's start. A scene ends where the next starts unless `to` is
given. `<script type="scene">JJ.hooks.ID = (tl, S, el) => {...}</script>` adds custom animation.
A template is a folder with template.html (placeholders __W__ __H__ __FPS__ __DUR__ __ORIENT__
__LANG__ __RUNTIME__ __DATA__ __SCENES__ __HOOKS__ __SUBS__ __TICKS__ __LAYOUT__ default) and
examples.html (scenes to copy from).
"""
from __future__ import annotations

import glob
import html
import json
import os
import re
import shutil
import subprocess
from typing import Dict, List, Optional

from .cuts import KeepRange, TimeMap
from .talk import norm_chars
from .util import find_ffmpeg, log, read_json, write_json

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")
HOLD = 1.5        # s the last picture stays after the last word
ANCHOR_ATTRS = ("at", "out", "lit", "fill", "draw", "pop", "grow", "strike")
PAGE = {"landscape": (1920, 1080), "portrait": (1080, 1920)}  # the page is designed at 1080p, whatever the source
FOCUS = {"landscape": [0.3, 0.06, 0.4, 0.94], "portrait": [0.0, 0.16, 1.0, 0.6]}  # where the face usually is


class VisualsError(ValueError):
    pass


def template_dir(name: str) -> str:
    d = name if os.path.isdir(name) else os.path.join(TEMPLATES, name)
    if not os.path.isfile(os.path.join(d, "template.html")):
        raise VisualsError(f"no template.html in {d}")
    return os.path.abspath(d)


# --- the edit -----------------------------------------------------------------------------------

def load_edit(edit: str) -> dict:
    """What the build needs from a jianjian edit folder."""
    rep = read_json(os.path.join(edit, "report.json"))
    cuts = read_json(os.path.join(edit, "cuts.json"))
    render = rep.get("render") or {}
    stem = os.path.splitext(os.path.basename(rep["input"]))[0]
    m = rep.get("media", {})
    w, h = m.get("width"), m.get("height")
    if render.get("file") and os.path.isfile(render["file"]):
        from .media import probe
        mi = probe(render["file"])
        w, h = mi.width, mi.height
    return {"report": rep, "keeps": [KeepRange(*k[:3], media=k[3] if len(k) > 3 else 0) for k in cuts["keep_ranges"]],
            "fps": int(cuts["settings"].get("fps", 30)), "speed": float(rep.get("speed") or 1.0),
            "mp4": render.get("file"), "burned": bool(render.get("burned_subtitles")), "stem": stem,
            "w": int(w), "h": int(h), "words": read_json(os.path.join(edit, "work", "transcript.json"))["words"]}


def final_words(words: List[dict], keeps: List[KeepRange], speed: float) -> List[dict]:
    """Words on the finished video's time, in the order they are heard (a cold open's words come
    first and again at their place)."""
    out = []
    starts = sorted(range(len(words)), key=lambda i: words[i]["s"])
    for k in keeps:
        if k.media:
            continue
        for i in starts:
            w = words[i]
            if k.src_start - 1e-6 <= w["s"] < k.src_end:
                out.append({"w": w["w"], "t": round((k.tl_start + w["s"] - k.src_start) / speed, 3),
                            "te": round((k.tl_start + min(w["e"], k.src_end) - k.src_start) / speed, 3)})
    return out


def parse_srt(path: str) -> List[dict]:
    out = []
    for block in re.split(r"\n\s*\n", open(path, encoding="utf-8").read().strip()):
        lines = block.strip().splitlines()
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)", lines[1] if len(lines) > 1 else "")
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        out.append({"s": g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, "e": g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000,
                    "lines": lines[2:]})
    return out


# --- anchors ------------------------------------------------------------------------------------

class Anchors:
    """Words as spoken -> seconds of the finished video, matched on letters and digits (works for
    Chinese and English alike)."""

    def __init__(self, words: List[dict]):
        self.words = words
        chars, owner = [], []
        for k, w in enumerate(words):
            c = norm_chars(w["w"])
            chars.append(c)
            owner += [k] * len(c)
        self.text, self.owner = "".join(chars), owner

    def find(self, phrase: str, after: float = 0.0, nth: int = 1) -> Optional[float]:
        p = norm_chars(phrase)
        if not p:
            return None
        i = self.text.find(p)
        while i >= 0:
            t = self.words[self.owner[i]]["t"]
            if t >= after - 1e-6:
                nth -= 1
                if nth == 0:
                    return t
            i = self.text.find(p, i + 1)
        return None

    def resolve(self, a: str, after: float, start: Optional[float] = None, what: str = "") -> float:
        m = re.match(r"^(?:#(\d+):)?(.*?)\s*([+-]\d+(?:\.\d+)?)?$", a.strip())
        nth, body, off = int(m.group(1) or 1), m.group(2).strip(), float(m.group(3) or 0)
        if body == "^":
            if start is None:
                raise VisualsError(f"'^' needs a scene start {what}")
            return start + off
        t = self.find(body, after, nth)
        if t is None:
            raise VisualsError(f"anchor not found after {after:.1f}s: {a!r} {what} (use words as they are spoken; "
                               f"check the transcript in the edit's .srt files)")
        return t + off


# --- build --------------------------------------------------------------------------------------

def read_scenes(folder: str) -> str:
    text = "".join(open(f, encoding="utf-8").read() for f in sorted(glob.glob(os.path.join(folder, "*.html"))))
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def versions(cfg: dict) -> List[Optional[str]]:
    """The languages a project renders, or [None] for a project with one subtitle setting."""
    return list(cfg.get("versions") or []) or [None]


def hf_dir(project: str, version: Optional[str]) -> str:
    return os.path.join(project, f"hf_{version}" if version else "hf")


def localize(body: str, lang: Optional[str], where: str) -> str:
    """<t en=".." zh=".."></t> -> the text in this version's language (the first one given when the
    project has no versions)."""
    def one(m):
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        if not at:
            raise VisualsError(f"{where}: <t> needs the text per language, e.g. <t en=\"Hi\" zh=\"你好\"></t>")
        if lang is None:
            return next(iter(at.values()))
        if lang not in at:
            raise VisualsError(f"{where}: <t {m.group(1)}> has no {lang} text")
        return at[lang]
    return re.sub(r"<t\s+([^>]*?)\s*/?>(?:\s*</t>)?", one, body)


def build_page(project: str, until: Optional[float] = None, version: Optional[str] = None) -> dict:
    cfg = read_json(os.path.join(project, "visuals.json"))
    ed = load_edit(cfg["edit"])
    tdir = template_dir(cfg.get("template", "plain"))
    orient = "portrait" if ed["h"] > ed["w"] else "landscape"
    fps, (W, H) = ed["fps"], PAGE[orient]
    fr = lambda t: round(round(t * fps) / fps, 4)  # noqa: E731
    spoken = TimeMap(ed["keeps"]).edited_duration / ed["speed"]
    total = spoken + HOLD
    dur = fr(min(until, total)) if until else fr(total)
    words = final_words(ed["words"], ed["keeps"], ed["speed"])
    A = Anchors(words)

    # subtitles: the edit's own, already on the final timeline (they follow any --cues fixes)
    subs = version or cfg.get("subtitles", "zh")
    text_lang = version or (subs if subs in ("zh", "en") else None)
    sub_html = []
    if subs != "none":
        which = {"zh": "zh", "en": "en", "bi": "bilingual"}[subs]
        srt = os.path.join(cfg["edit"], f"{ed['stem']}.{which}.srt")
        cues = parse_srt(srt) if os.path.isfile(srt) else []
        if not cues and words:
            raise VisualsError(f"no {which} subtitles in {srt}: make the edit with --subs bi (both languages)")
        for i, c in enumerate(x for x in cues if x["s"] < dur - 0.3):
            spans = "".join(f'<span class="l{k}">{html.escape(t)}</span>' for k, t in enumerate(c["lines"]))
            sub_html.append(f'<div id="sub-{i:03d}" class="clip sub" data-start="{fr(c["s"])}" '
                            f'data-duration="{fr(min(c["e"], dur) - c["s"])}" data-track-index="9"><div>{spans}</div></div>')

    # chapters: ticks on the progress line
    chapters = []
    cpath = os.path.join(project, "chapters.tsv")
    if os.path.isfile(cpath):
        for line in open(cpath, encoding="utf-8"):
            if line.strip() and not line.startswith("#"):
                name, a = (line.rstrip("\n").split("\t") + [""])[:2]
                name = localize(name, text_lang, "chapters.tsv")
                t = 0.0 if not chapters else A.resolve(a, chapters[-1]["t"] + 1, what="(chapters.tsv)")
                chapters.append({"name": name, "t": round(t, 3)})
    ticks = "".join(f'<i style="left:{c["t"] / total * 100:.3f}%"></i>' for c in chapters[1:])

    # scenes
    src = read_scenes(os.path.join(project, "scenes"))
    hooks = "\n".join(re.findall(r'<script type="scene">(.*?)</script>', src, re.S))
    src = re.sub(r'<script type="scene">.*?</script>', "", src, flags=re.S)
    raw = []
    for m in re.finditer(r"<scene\s+([^>]*)>(.*?)</scene>", src, re.S):
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        if "id" not in at or "from" not in at:
            raise VisualsError(f"a scene needs id and from: <scene {m.group(1)}>")
        raw.append((at, m.group(2)))
    prev = 0.0
    for at, _ in raw:
        at["s"] = max(0.0, A.resolve(at["from"], prev, what=f"(scene {at['id']} from)") - 0.1)
        prev = at["s"] + 0.3
    scenes, scene_html, warnings = [], [], []
    for i, (at, body) in enumerate(raw):
        s = at["s"]
        e = (A.resolve(at["to"], s, s, f"(scene {at['id']} to)") - 0.1 if "to" in at
             else (raw[i + 1][0]["s"] if i + 1 < len(raw) else total))
        if s >= dur - 0.5:
            continue
        e = min(e, dur)

        def res(m, s=s, e=e, sid=at["id"]):
            t = A.resolve(m.group(2), s - 0.2, s, f"(scene {sid} data-{m.group(1)})")
            if not s - 0.5 <= t <= e + 0.6:
                warnings.append(f"scene {sid}: data-{m.group(1)}={m.group(2)!r} is at {t:.1f}s, outside the scene "
                                f"{s:.1f}-{e:.1f}s")
            return f'data-{m.group(1)}="{fr(t)}"'
        body = re.sub(r'data-(' + "|".join(ANCHOR_ATTRS) + r')="([^"]*)"', res, body)
        body = localize(body, text_lang, f"scene {at['id']}")
        spk = at.get("spk", "small")
        if spk not in ("full", "big", "small"):
            raise VisualsError(f"scene {at['id']}: spk must be full, big or small")
        scenes.append({"id": at["id"], "s": fr(s), "e": fr(e), "spk": spk})
        scene_html.append(f'<div id="sc-{at["id"]}" class="clip scene" data-start="{fr(s)}" '
                          f'data-duration="{fr(e - s + 0.25)}" data-track-index="3">{body}</div>')

    data = {"dur": dur, "total": round(total, 3), "w": W, "h": H, "fps": fps, "scenes": scenes,
            "chapters": chapters, "focus": cfg.get("focus") or FOCUS[orient], "text": text_lang}
    page = open(os.path.join(tdir, "template.html"), encoding="utf-8").read()
    rep = {"__W__": W, "__H__": H, "__FPS__": fps, "__DUR__": dur, "__ORIENT__": orient, "__LANG__": subs,
           "__RUNTIME__": open(os.path.join(TEMPLATES, "runtime.js"), encoding="utf-8").read(),
           "__DATA__": json.dumps(data, ensure_ascii=False), "__SCENES__": "\n".join(scene_html),
           "__HOOKS__": hooks, "__SUBS__": "\n".join(sub_html), "__TICKS__": ticks,
           "__LAYOUT__": json.dumps(cfg.get("layout")) if cfg.get("layout") else "null"}
    for k, v in rep.items():
        page = page.replace(k, str(v))
    left = sorted(set(re.findall(r"__[A-Z0-9]+__", page)))
    if left:
        raise VisualsError(f"unfilled placeholders in the template: {left}")
    hf = hf_dir(project, version)
    os.makedirs(os.path.join(hf, "assets"), exist_ok=True)
    with open(os.path.join(hf, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    if os.path.isdir(os.path.join(tdir, "assets")):
        shutil.copytree(os.path.join(tdir, "assets"), os.path.join(hf, "assets"), dirs_exist_ok=True)
    write_json(os.path.join(hf, "timing.json"), {**data, "words": len(words)})
    return {"page": os.path.join(hf, "index.html"), "hf": hf, "version": version, "dur": dur, "size": (W, H), "total": total, "scenes": scenes,
            "subtitles": len(sub_html), "chapters": len(chapters), "warnings": warnings, "edit": ed}


def cut_assets(hfs: List[str], ed: dict, dur: float, size) -> None:
    """The speaker picture at the page's size (no sound) and the sound, held past the last word: made
    in the first page folder, linked into the others (every version plays the same picture)."""
    if not ed["mp4"] or not os.path.isfile(ed["mp4"]):
        raise VisualsError("the edit has no MP4: run jianjian edit with --no-burn first")
    a = os.path.join(hfs[0], "assets")
    ff = find_ffmpeg()
    d = f"{dur + 0.2:.3f}"
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", ed["mp4"], "-vf",
                    f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase,crop={size[0]}:{size[1]},"
                    f"tpad=stop_mode=clone:stop_duration={HOLD + 1}", "-t", d, "-an", "-c:v", "libx264", "-preset", "fast",
                    "-crf", "16", "-g", str(ed["fps"]), "-pix_fmt", "yuv420p", os.path.join(a, "cut.mp4")], check=True)
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", ed["mp4"], "-af", f"apad=pad_dur={HOLD + 1}",
                    "-t", d, "-vn", "-c:a", "pcm_s16le", os.path.join(a, "cut.wav")], check=True)
    for other in hfs[1:]:
        for name in ("cut.mp4", "cut.wav"):
            dst = os.path.join(other, "assets", name)
            if os.path.exists(dst):
                os.remove(dst)
            try:
                os.link(os.path.join(a, name), dst)
            except OSError:
                shutil.copyfile(os.path.join(a, name), dst)


def new_project(edit: str, project: str, template: str, subs: str, langs: Optional[List[str]] = None) -> Dict[str, str]:
    edit = os.path.abspath(edit)
    if not os.path.isfile(os.path.join(edit, "report.json")):
        raise VisualsError(f"{edit} isn't a jianjian edit folder (no report.json)")
    ed = load_edit(edit)
    if langs and any(x not in ("en", "zh") for x in langs):
        raise VisualsError("versions are en and/or zh")
    if ed["burned"] and (subs != "none" or langs):
        raise VisualsError("the edit's MP4 has subtitles burned in, and the page draws its own: rerun the edit with "
                           "--no-burn (jianjian rerun keeps the rest), or use --subs none")
    tdir = template_dir(template)
    if os.path.exists(os.path.join(project, "visuals.json")):
        raise VisualsError(f"{project} already has visuals.json")
    os.makedirs(os.path.join(project, "scenes"), exist_ok=True)
    write_json(os.path.join(project, "visuals.json"), {"edit": edit, "template": tdir if template not in os.listdir(TEMPLATES) else template,
                                                       "subtitles": subs, "versions": langs or None,
                                                       "focus": None, "layout": None})
    ex = os.path.join(tdir, "examples.html")
    if os.path.isfile(ex):
        shutil.copyfile(ex, os.path.join(project, "scenes", "00_examples.html"))
    with open(os.path.join(project, "chapters.tsv"), "w", encoding="utf-8") as f:
        f.write("# chapter name <TAB> first words of the chapter as spoken (the first chapter starts at 0)\n")
    return {"project": project, "orientation": "portrait" if ed["h"] > ed["w"] else "landscape"}


def render(hf: str, out: str, fps: int) -> str:
    from .animations import HYPERFRAMES, find_npx
    npx = find_npx()
    if not npx:
        raise VisualsError("HyperFrames needs Node.js (npx): install Node, then run this again")
    env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1")
    log(f"rendering with {HYPERFRAMES} ...")
    proc = subprocess.run([npx, "--yes", HYPERFRAMES, "render", hf, "--fps", str(fps),
                           "--quality", "delivery", "-o", out, "--strict"], capture_output=True, text=True, env=env)
    if proc.returncode != 0 or not os.path.exists(out):
        lines = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", (proc.stdout or "") + (proc.stderr or "")).splitlines()
        raise VisualsError("HyperFrames failed:\n" + "\n".join(x for x in lines if x.strip())[-3000:])
    return out
