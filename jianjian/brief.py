"""Before an edit: what kind of video this is, asked in at most four plain questions.

`jianjian intake VIDEO...` looks at the files (orientation, length, frame rate, spoken language, a
script next to them, answers a planning tool already wrote) and prints JSON: the facts, and the
questions still open, each in Chinese and English with options and a recommended answer. Every
agent asks the same questions; it asks them in the user's language (another language: translate
the meaning, keep the options).

`jianjian brief VIDEO... --answers answers.json` checks the answers, picks the video type (recipe)
and its settings, writes <out>/brief.json and prints the confirmation sheet and the commands to run.
`jianjian brief --confirm <out or brief.json>` records the user's OK; `jianjian edit` then takes its
settings from the brief (`--brief`, or the brief.json in the output folder) instead of flags.
"""
from __future__ import annotations

import glob
import json
import os
import shlex
import time
from typing import Dict, List, Optional

QUESTIONS_VERSION = 1
BRIEF_VERSION = 1
SHORT_PLATFORMS = {"douyin", "xiaohongshu", "kuaishou", "channels", "wechat-channels", "shipinhao", "tiktok",
                   "instagram", "reels", "shorts", "youtube-shorts", "x", "twitter"}
LONG_PLATFORMS = {"bilibili", "youtube"}
ANSWER_FILES = ("brief_answers.json", "working/brief_answers.json", "../working/brief_answers.json")
SCRIPT_EXT = (".md", ".txt", ".docx")
SCRIPT_WORDS = ("script", "稿", "台词", "口播", "讲稿")  # a text file named like a script, not any notes

# --- the questions ------------------------------------------------------------------------------

QUESTIONS: List[dict] = [
    {"id": "type",
     "zh": "这是什么视频？", "en": "What kind of video is this?",
     "options": [
         {"id": "talk-visuals", "zh": "一个人对着镜头讲，配讲解画面", "en": "One person talking to camera, with explainer visuals"},
         {"id": "talk", "zh": "一个人对着镜头讲，只剪不加画面", "en": "One person talking to camera, just the edit"},
         {"id": "episode", "zh": "两个人或多人聊（播客、访谈）", "en": "Two or more people talking (podcast, interview)"},
         {"id": "clips", "zh": "已经剪好，想切成短视频", "en": "Already edited: cut it into short clips"}]},
    {"id": "platforms",
     "zh": "发到哪里？", "en": "Where will it go?",
     "options": [
         {"id": "short", "zh": "抖音、小红书、视频号（或 TikTok、Reels、Shorts）", "en": "Short-video feeds: TikTok, Reels, Shorts (or Douyin, Xiaohongshu)"},
         {"id": "long", "zh": "B 站、YouTube 长视频", "en": "Long-form: YouTube, Bilibili"},
         {"id": "both", "zh": "都发", "en": "Both"}],
     "skip_if": {"type": ["clips"]}},
    {"id": "clean",
     "zh": "剪到多干净？", "en": "How clean should the cut be?",
     "options": [
         {"id": "pauses", "zh": "只去长停顿", "en": "Only take out long pauses"},
         {"id": "fillers", "zh": "也去“嗯、啊”和重说", "en": "Also take out um/uh and restarts"},
         {"id": "script", "zh": "我想自己过一遍稿子，标出要删的", "en": "I'll go through the transcript and mark what goes"}],
     "skip_if": {"type": ["clips"]}},
    {"id": "subtitles",
     "zh": "字幕？", "en": "Subtitles?",
     "options": [
         {"id": "zh", "zh": "中文", "en": "Chinese"},
         {"id": "en", "zh": "英文", "en": "English"},
         {"id": "bi", "zh": "中英双语", "en": "Chinese and English"},
        {"id": "two", "zh": "中英两版（各出一个视频，画面上的字也跟着换）",
         "en": "Two videos: one in English, one in Chinese (the text on screen too)"},
         {"id": "none", "zh": "不要", "en": "None"}]},
]
QID = {q["id"]: q for q in QUESTIONS}

RECIPES: Dict[str, dict] = {
    "talk-visuals": {"zh": "口播加讲解画面", "en": "talk with explainer visuals"},
    "talk": {"zh": "口播", "en": "talk"},
    "episode": {"zh": "播客整期", "en": "full episode"},
    "clips": {"zh": "从成片切短视频", "en": "clips from a finished video"},
}


# --- facts --------------------------------------------------------------------------------------

def _orientation(w: int, h: int) -> str:
    return "vertical" if h > w * 1.1 else "horizontal" if w > h * 1.1 else "square"


def find_scripts(videos: List[str]) -> List[str]:
    """Text files next to the videos (or in a working/ folder beside them) that may be the script."""
    seen = []
    for v in videos:
        d = os.path.dirname(os.path.abspath(v))
        for folder in (d, os.path.join(d, "working"), os.path.join(os.path.dirname(d), "working"),
                       os.path.dirname(d)):
            for p in sorted(glob.glob(os.path.join(folder, "*"))):
                name = os.path.basename(p).lower()
                if (p.lower().endswith(SCRIPT_EXT) and os.path.isfile(p) and p not in seen
                        and any(k in name for k in SCRIPT_WORDS)):
                    seen.append(p)
    return seen


def find_answers(videos: List[str]) -> Optional[str]:
    for v in videos:
        d = os.path.dirname(os.path.abspath(v))
        for rel in ANSWER_FILES:
            p = os.path.normpath(os.path.join(d, rel))
            if os.path.isfile(p):
                return p
    return None


def detect_language(path: str) -> str:
    """zh / en / mixed from a few 30-s windows (loads the Whisper model: ~10 s)."""
    from faster_whisper import WhisperModel

    from . import asr
    audio = asr.load_audio(path)
    model = WhisperModel(asr.MODEL_ALIASES["turbo"], device="cpu", compute_type="int8")
    counts = asr.detect_languages(model, audio, n=4)
    kind, _ = asr.pick_prompt(counts)
    return {"bi": "mixed"}.get(kind, kind)


def facts(videos: List[str], detect: bool = True) -> dict:
    from .media import probe
    files = []
    for v in videos:
        m = probe(os.path.abspath(v))
        f = {"path": os.path.abspath(v), "duration": round(m.duration, 2), "width": m.width, "height": m.height,
             "fps": round(m.fps, 2), "orientation": _orientation(m.width, m.height), "audio": m.has_audio}
        if m.rotation:
            f["rotation"] = m.rotation
        if m.hdr:
            f["hdr"] = m.hdr
        if detect and m.has_audio:
            try:
                f["language"] = detect_language(v)
            except Exception as e:  # no model yet, or no faster-whisper: ask instead
                f["language_error"] = str(e)[:200]
        files.append(f)
    out = {"files": files, "duration": round(sum(f["duration"] for f in files), 2),
           "orientation": files[0]["orientation"] if len({f["orientation"] for f in files}) == 1 else "mixed",
           "scripts": find_scripts(videos)}
    langs = {f.get("language") for f in files} - {None}
    if langs:
        out["language"] = langs.pop() if len(langs) == 1 else "mixed"
    ans = find_answers(videos)
    if ans:
        out["answers_file"] = ans
    return out


# --- answers ------------------------------------------------------------------------------------

def normalize_answers(raw: dict, orientation: str = "") -> dict:
    """Answers as this module names them, from ours or a planning tool's file (platform lists,
    "zh+en" subtitles, a script path, a speed). YouTube takes a vertical video as a Short."""
    a = {}
    for k in ("type", "clean", "speed", "script", "highlights"):
        if raw.get(k) not in (None, ""):
            a[k] = raw[k]
    p = raw.get("platforms")
    if isinstance(p, str) and p in ("short", "long", "both"):
        a["platforms"] = p
    elif p:
        names = {str(x).lower() for x in (p if isinstance(p, list) else [p])}
        long_names = LONG_PLATFORMS - ({"youtube"} if orientation == "vertical" else set())
        short = bool(names & SHORT_PLATFORMS) or ("youtube" in names and orientation == "vertical")
        long_ = bool(names & long_names)
        a["platforms"] = "both" if short and long_ else "long" if long_ else "short"
        a["platform_names"] = sorted(names)
    s = raw.get("subtitles")
    if s:
        s = str(s).lower().replace(" ", "")
        a["subtitles"] = {"zh+en": "bi", "en+zh": "bi", "bilingual": "bi", "chinese": "zh", "english": "en",
                          "off": "none", "en,zh": "two", "zh,en": "two", "en|zh": "two", "zh|en": "two",
                          "separate": "two", "versions": "two", "两版": "two", "中英两版": "two"}.get(s, s)
    return a


def _skipped(q: dict, answers: dict) -> bool:
    return any(answers.get(k) in v for k, v in q.get("skip_if", {}).items())


def recommend(qid: str, f: dict, answers: dict) -> str:
    """The recommended option for a question, from the facts and the answers so far."""
    if qid == "type":
        return "episode" if f["duration"] > 15 * 60 else "talk"
    if qid == "platforms":
        return "short" if f["orientation"] == "vertical" else "long" if f["duration"] > 5 * 60 else "both"
    if qid == "clean":
        if answers.get("type", recommend("type", f, answers)).startswith("talk"):
            return "script" if f.get("scripts") else "fillers"
        return "fillers"
    if qid == "subtitles":
        return "bi"
    raise KeyError(qid)


WHY = {
    ("type", "episode"): ("录像超过 15 分钟，多半是对谈。", "Over 15 minutes, so probably a conversation."),
    ("type", "talk"): ("录像不长，多半是一个人讲。", "Short, so probably one person talking."),
    ("platforms", "short"): ("竖屏，适合短视频平台。", "Vertical, made for short-video feeds."),
    ("platforms", "long"): ("横屏而且较长，适合长视频。", "Horizontal and long: long-form."),
    ("platforms", "both"): ("横屏但不长，两边都可以。", "Horizontal but short: either works."),
    ("clean", "script"): ("旁边有稿子，按稿子标最干净。", "There's a script next to it: marking the transcript gives the cleanest cut."),
    ("clean", "fillers"): ("自动去口头禅，可疑的列出来给你确认。", "Fillers go automatically; doubtful ones are listed for you."),
    ("subtitles", "bi"): ("中英双语两边观众都能看。", "Both audiences can follow."),
    ("subtitles", "two"): ("两个平台的观众各看自己语言的一版。", "Each audience gets a version in its own language."),
}


def open_questions(f: dict, answers: dict) -> List[dict]:
    qs = []
    for q in QUESTIONS:
        if q["id"] in answers or _skipped(q, answers):
            continue
        rec = recommend(q["id"], f, answers)
        why = WHY.get((q["id"], rec), ("", ""))
        qs.append({**{k: v for k, v in q.items() if k != "skip_if"}, "recommended": rec,
                   "why_zh": why[0], "why_en": why[1]})
    return qs


def known_answers(path: Optional[str], orientation: str = "") -> dict:
    """Answers from a planning tool's file; a relative script path is relative to the project folder
    (the parent of a working/ folder)."""
    if not path:
        return {}
    known = normalize_answers(json.load(open(path, encoding="utf-8")), orientation)
    if known.get("script") and not os.path.isabs(known["script"]):
        d = os.path.dirname(os.path.abspath(path))
        base = os.path.dirname(d) if os.path.basename(d) == "working" else d
        known["script"] = os.path.join(base, known["script"])
    return known


def intake(videos: List[str], answers_path: Optional[str] = None, detect: bool = True) -> dict:
    f = facts(videos, detect=detect)
    known = known_answers(answers_path or f.get("answers_file"), f["orientation"])
    return {"questions_version": QUESTIONS_VERSION, "facts": f, "known": known,
            "questions": open_questions(f, known),
            "next": "Ask the open questions in the user's language (at most four), then run: jianjian brief "
                    + " ".join(json.dumps(v) for v in videos) + " --answers <answers.json>"}


# --- the brief ----------------------------------------------------------------------------------

def settings(answers: dict, f: dict) -> dict:
    """jianjian edit settings that follow from the answers."""
    t, plat = answers["type"], answers.get("platforms", "short")
    short = plat in ("short", "both")
    two = answers["subtitles"] == "two"
    # two versions: the edit makes both subtitle tracks and a clean MP4; the visuals page draws one
    # language per version (jianjian visuals --versions en,zh)
    s = {"subs": "bi" if two else answers["subtitles"]}
    if two:
        s["burn"] = False
    if t in ("talk", "talk-visuals"):
        s.update(preset="shorts" if short else "youtube", speed=1.2 if short else 1.0)
        if answers.get("clean") == "fillers":
            s["cut_fillers"] = True
    elif t == "episode":
        s.update(preset="conversation", speed=1.05)
        if answers.get("clean") in ("fillers", "script"):
            s["cut_fillers"] = True
    else:  # clips
        s.update(speed=1.2, vertical=True)
    if "speed" in answers:
        s["speed"] = float(answers["speed"])
    if short and t != "clips":
        s["loudness"] = -14
    if f.get("language") in ("zh", "en"):
        s["lang"] = f["language"]
    return s


def checkpoints(answers: dict) -> List[dict]:
    """Where the job stops for the user to look, in order."""
    t = answers["type"]
    cps = []
    if t.startswith("talk") and answers.get("clean") == "script":
        cps.append({"id": "marked-transcript", "zh": "看一遍我标好的稿子，删掉不要的行", "en": "go through the transcript I marked and delete the lines you don't want"})
    if t == "episode":
        cps.append({"id": "content-cuts", "zh": "决定哪些段落剪掉（我先列出建议）", "en": "decide which passages to cut (I list suggestions first)"})
    if t == "talk-visuals":
        cps += [{"id": "style", "zh": "从三张截图里选一个画面风格", "en": "pick a visual style from three screenshots"},
                {"id": "sample", "zh": "看一段 10–30 秒的样片", "en": "watch a 10–30 s sample"}]
    if t == "clips":
        cps.append({"id": "candidates", "zh": "从我挑的片段里选要做哪几条", "en": "choose which of my picked moments to make"})
    if answers.get("subtitles") != "none" and t != "clips":
        cps.append({"id": "subtitles", "zh": "扫一遍字幕（名字、专有名词）", "en": "skim the subtitles (names, terms)"})
    cps.append({"id": "final", "zh": "看成片，先听我标出的几处切点", "en": "watch the result, starting with the cuts I point out"})
    if t == "episode" and answers.get("platforms") in ("short", "both"):
        cps.append({"id": "highlights", "zh": "从高光候选里选要做的短视频", "en": "choose highlights for the short clips"})
    return cps


def _minutes(sec: float) -> int:
    return max(1, round(sec / 60))


def sheet(answers: dict, f: dict, s: dict, lang: str = "zh") -> str:
    """The confirmation sheet, in plain words, for the agent to pass on as is."""
    zh = lang == "zh"
    t = answers["type"]
    do = []
    clean = answers.get("clean")
    if t != "clips":
        do.append({"pauses": ("去掉长停顿", "take out long pauses"),
                   "fillers": ("去掉长停顿、“嗯啊”和重说", "take out long pauses, um/uh and restarts"),
                   "script": ("按你标好的稿子删掉重说和不要的行，再去掉长停顿",
                              "cut the retakes and lines you mark, then the long pauses")}[clean][0 if zh else 1])
    else:
        do.append("挑出适合做短视频的片段，切成竖版" if zh else "pick moments that work as short clips and cut them vertical")
    if s.get("speed", 1.0) != 1.0:
        do.append(f"整体 {s['speed']:g} 倍速" if zh else f"speed it up to {s['speed']:g}x overall")
    subs = {"zh": ("中文字幕", "Chinese subtitles"), "en": ("英文字幕", "English subtitles"),
            "bi": ("中英双语字幕", "Chinese and English subtitles"), "none": ("不加字幕", "no subtitles"),
            "two": ("出英文字幕版和中文字幕版两个视频，画面上的字也跟着字幕的语言",
                    "make two videos, one with English and one with Chinese subtitles, the text on screen in the same language")
            }[answers["subtitles"]]
    do.append(subs[0 if zh else 1])
    if t == "talk-visuals":
        do.append("配讲解画面" if zh else "add explainer visuals")
    if s.get("loudness"):
        do.append("音量调到短视频平台的标准" if zh else "set the loudness to what short-video feeds expect")
    if t == "episode" and answers.get("platforms") in ("short", "both"):
        do.append("另外挑几段高光做短视频" if zh else "also pick highlights for short clips")
    dont = "配乐、找素材、特效" if zh else "music, stock footage, effects"
    you = [c["zh" if zh else "en"] for c in checkpoints(answers)]
    machine = _minutes(f["duration"] * 0.3 + 30)
    first = {"marked-transcript": ("第一步先出标好的稿子给你看", "First I'll send you the marked transcript"),
             "content-cuts": ("第一步先列出建议剪掉的段落给你看", "First I'll list the passages I suggest cutting"),
             "candidates": ("第一步先列出候选片段给你看", "First I'll list the candidate moments")}
    step = next((first[c["id"]] for c in checkpoints(answers) if c["id"] in first),
                ("第一步先剪出来给你看", "First I'll make the cut for you to watch"))
    sep = "，" if zh else ", "
    if zh:
        return (f"我会做：{sep.join(do)}。\n我不会做：{dont}。\n需要你做：{'；'.join(you)}。\n"
                f"机器处理大约 {machine} 分钟（不算你看的时间）。\n{step[0]}。可以开始吗？")
    return (f"I'll do: {sep.join(do)}.\nI won't do: {dont}.\nYou'll need to: {'; '.join(you)}.\n"
            f"Machine time about {machine} min (not counting your reviews).\n{step[1]}. Shall I start?")


def commands(answers: dict, s: dict, videos: List[str], brief_path: str) -> List[str]:
    """What the agent runs after the user says yes, in order (# lines are steps for the agent)."""
    t, v, bp = answers["type"], shlex.quote(os.path.abspath(videos[0])), shlex.quote(brief_path)
    if t == "clips":
        return [f"# read the subtitles or transcript of {v}, pick moments (skill/recipes/clips.md), then:",
                f"jianjian clips {v} NAME=START-END ..."]
    cmds = []
    if len(videos) > 1:
        cmds.append("# several files: join them first (docs/PITFALLS.md: joining recordings from different apps)")
    if t.startswith("talk") and answers.get("clean") == "script":
        talk_dir = shlex.quote(os.path.splitext(os.path.abspath(videos[0]))[0] + "_talk")
        cmds += [f"jianjian talk transcript {v}" + (f" --lang {s['lang']}" if s.get("lang") else ""),
                 "# flag the lines (skill/reference/marking-transcript.md"
                 + (f"; the script is {shlex.quote(answers['script'])}" if answers.get("script") else "")
                 + "), wait for the user's marks, then:",
                 f"jianjian talk plan {talk_dir}",
                 "# decide the plan's todo items, then:",
                 f"jianjian talk assemble {talk_dir}",
                 f"jianjian talk verify {talk_dir}",
                 f"jianjian edit {talk_dir}/assembled.mov --brief {bp}"]
    else:
        cmds.append(f"jianjian edit {v} --brief {bp}")
    if answers.get("subtitles") == "two" and t in ("talk", "talk-visuals"):
        src = videos[0] if not (t.startswith("talk") and answers.get("clean") == "script") \
            else os.path.join(os.path.splitext(os.path.abspath(videos[0]))[0] + "_talk", "assembled.mov")
        edit_dir = os.path.join(os.path.dirname(os.path.abspath(src)), os.path.splitext(os.path.basename(src))[0] + "_edit")
        cmds.append(f"jianjian visuals new {shlex.quote(edit_dir)} --versions en,zh")
        if t == "talk-visuals":
            cmds.append("# write the scenes, text as <t en=\"..\" zh=\"..\"></t> (skill/recipes/talk-visuals.md), then:")
        else:
            cmds.append("# no scenes needed: the two versions only differ in their subtitles")
        cmds.append(f"jianjian visuals render {shlex.quote(edit_dir + '_visuals')}")
    elif t == "talk-visuals":
        cmds.append("# then the visuals: skill/recipes/talk-visuals.md")
    return cmds


def make_brief(videos: List[str], answers: dict, f: dict, out: str, lang: str = "zh") -> dict:
    missing = [q["id"] for q in open_questions(f, answers)]
    if missing:
        raise ValueError("still to answer: " + ", ".join(missing))
    for qid in ("type", "platforms", "clean", "subtitles"):
        if qid in answers and answers[qid] not in {o["id"] for o in QID[qid]["options"]}:
            raise ValueError(f"{qid}: {answers[qid]!r} is not one of " + ", ".join(o["id"] for o in QID[qid]["options"]))
    s = settings(answers, f)
    brief_path = os.path.join(out, "brief.json")
    return {"brief_version": BRIEF_VERSION, "questions_version": QUESTIONS_VERSION,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "videos": [os.path.abspath(v) for v in videos],
            "facts": f, "answers": answers, "recipe": answers["type"], "settings": s,
            "checkpoints": checkpoints(answers), "commands": commands(answers, s, videos, brief_path),
            "sheet": {"zh": sheet(answers, f, s, "zh"), "en": sheet(answers, f, s, "en")}, "lang": lang,
            "confirmed": None}


def apply_to_args(brief: dict, a) -> None:
    """Fill `jianjian edit` arguments from a confirmed brief; flags given on the command line win."""
    s = brief["settings"]
    if not (a.preset or a.no_cut or (a.max_pause and a.keep_pause)):
        a.preset = s.get("preset")
    defaults = {"speed": 1.0, "subs": "bi", "cut_fillers": False, "lang": "auto", "loudness": "auto", "burn": True}
    for k, d in defaults.items():
        if k in s and getattr(a, k, d) == d:
            setattr(a, k, str(s[k]) if k == "loudness" else s[k])
