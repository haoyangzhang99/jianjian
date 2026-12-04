"""jianjian — local video editing: pauses out, bilingual subtitles in, an MP4 out.

    jianjian edit VIDEO [options]     full job: pauses, bilingual subtitles, MP4 (+ Kdenlive project on request)
    jianjian rerun OUT_FOLDER         repeat an edit from its job.json
    jianjian clips VIDEO NAME=A-B ... cut a finished video into clips (series parts, highlights)
    jianjian doctor                   check the environment
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import sys
import time

from . import __version__
from .cuts import PRESET_ALIASES, PRESETS, preset_table
from .edit import pick_mt_model
from .job import changed as file_changed
from .util import die, find_ffmpeg, ffmpeg_caps, is_mac, log, mac_ram_gb, read_json


def _seconds(t: str) -> float:
    """"312.4", "5:12.4" or "1:05:12.4" -> seconds."""
    v = 0.0
    for part in t.strip().split(":"):
        v = v * 60 + float(part)
    return v


def parse_span(text: str):
    """--hook value "START-END" (source time, seconds or m:ss) -> (start, end)."""
    a, sep, b = text.partition("-")
    try:
        span = (_seconds(a), _seconds(b))
    except ValueError:
        span = None
    if not sep or not span or span[1] <= span[0]:
        raise argparse.ArgumentTypeError(f"expected START-END in source time, e.g. 312.4-318.9 or 5:12.4-5:18.9, "
                                         f"got {text!r}")
    return span


def parse_insert(text: str):
    """--insert value "AT=CLIP" (AT: source time of the recording, seconds or m:ss) -> (seconds, path)."""
    at, sep, path = text.partition("=")
    try:
        t = _seconds(at)
    except ValueError:
        t = None
    path = os.path.abspath(os.path.expanduser(path))
    if not sep or t is None or t < 0:
        raise argparse.ArgumentTypeError(f"expected AT=CLIP, e.g. 312.4=clip.mov or 5:12.4=clip.mov, got {text!r}")
    if not os.path.isfile(path):
        raise argparse.ArgumentTypeError(f"clip not found: {path}")
    return t, path


def cmd_edit(a) -> int:
    """jianjian edit: see jianjian/edit.py."""
    from .edit import EditJob
    return EditJob(a).run()


def cmd_intake(a) -> int:
    """Facts about the videos and the questions still open, as JSON for the agent."""
    from .brief import intake
    for v in a.videos:
        if not os.path.isfile(v):
            die(f"not found: {v}")
    import contextlib
    with contextlib.redirect_stdout(sys.stderr):  # progress lines to stderr: stdout is the JSON
        res = intake(a.videos, a.answers, detect=not a.no_detect)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def cmd_brief(a) -> int:
    """Answers -> brief.json + the confirmation sheet; --confirm records the user's OK."""
    from .brief import facts, known_answers, make_brief, normalize_answers
    from .util import write_json
    if a.confirm:
        path = os.path.abspath(os.path.expanduser(a.confirm))
        if os.path.isdir(path):
            path = os.path.join(path, "brief.json")
        if not os.path.isfile(path):
            die(f"no brief at {path}")
        b = read_json(path)
        b["confirmed"] = time.strftime("%Y-%m-%d %H:%M:%S")
        write_json(path, b)
        print(f"confirmed: {path}")
        return 0
    if not a.videos:
        die("give the videos (and --answers), or --confirm BRIEF")
    for v in a.videos:
        if not os.path.isfile(v):
            die(f"not found: {v}")
    f = facts(a.videos, detect=False)
    answers = known_answers(a.known or f.get("answers_file"), f["orientation"])
    if a.answers:
        answers.update(normalize_answers(read_json(a.answers), f["orientation"]))
    if a.language:
        f["language"] = a.language
    stem = os.path.splitext(os.path.basename(a.videos[0]))[0]
    out = os.path.abspath(os.path.expanduser(a.out or os.path.join(os.path.dirname(os.path.abspath(a.videos[0])),
                                                                   f"{stem}_edit")))
    try:
        b = make_brief(a.videos, answers, f, out, lang=a.ui_lang)
    except ValueError as e:
        die(f"brief: {e}")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "brief.json")
    write_json(path, b)
    print(b["sheet"][a.ui_lang])
    print(f"\n# brief: {path}\n# after the user's OK:\njianjian brief --confirm {shlex.quote(path)}")
    print("\n".join(b["commands"]))
    return 0


def cmd_rerun(a) -> int:
    """Repeat an edit from its job.json: same arguments, from the same folder. Cached analysis and
    translations are reused when their inputs are unchanged, and the MP4 gets a new name."""
    from .job import JOB_VERSION as current
    path = os.path.abspath(os.path.expanduser(a.job))
    if os.path.isdir(path):
        path = os.path.join(path, "job.json")
    if not os.path.isfile(path):
        die(f"no job.json at {path} (it is written by jianjian edit from this version on)")
    job = read_json(path)
    if "job" in job and "argv" not in job:  # a report.json
        job = job["job"]
    if job.get("cmd") != "edit" or not job.get("argv"):
        die(f"{path}: not an edit job, or it has no recorded arguments")
    if job.get("job_version", 0) > current:
        die(f"{path} was written by a newer jianjian ({job.get('jianjian')}); update jianjian first")
    for fp in job.get("inputs", []):
        if not os.path.isfile(fp["path"]):
            die(f"input missing: {fp['path']}")
        if file_changed(fp, fp["path"]):
            log(f"NOTE: {fp['path']} changed since that run; the result will differ")
    if job.get("jianjian") != __version__:
        log(f"NOTE: that run used jianjian {job.get('jianjian')}, this is {__version__}")
    if os.path.isdir(job.get("cwd", "")):
        os.chdir(job["cwd"])
    log(f"rerun: jianjian {' '.join(job['argv'])}")
    return main(job["argv"])


def _talk_dir(path: str) -> str:
    from .talk import folder_for
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.isfile(path):
        return folder_for(path)
    if not os.path.isdir(path):
        die(f"not found: {path}")
    return path


def cmd_talk(a) -> int:
    """A scripted solo talk: transcript to mark, the speaker's edit, the plan, assembly, check."""
    from . import talk
    from .job import unique_path
    from .util import write_json
    if a.talk_cmd == "transcript":
        if not os.path.isfile(a.video):
            die(f"not found: {a.video}")
        folder = os.path.abspath(a.dir) if a.dir else talk.folder_for(a.video)
        try:
            r = talk.make_transcript(a.video, folder, a.lang, a.english, a.model)
        except FileExistsError as e:
            die(str(e))
        print(f"{r['lines']} lines ({r['words']} words, language {r['language'] or 'mixed'}) -> {r['transcript']}\n"
              f"Untouched copy: {os.path.join(folder, 'transcript.orig.md')}. Add the flags and notes to "
              f"transcript.md, copy it over transcript.orig.md again, then send it to the speaker.")
        return 0
    folder = _talk_dir(a.dir)
    md, orig = os.path.join(folder, "transcript.md"), os.path.join(folder, "transcript.orig.md")
    meta_path = os.path.join(folder, "talk.json")
    meta = read_json(meta_path) if os.path.isfile(meta_path) else {}
    read = lambda f: open(f, encoding="utf-8").read()  # noqa: E731
    if a.talk_cmd == "diff":
        r = talk.diff(read(orig), read(md))
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=1))
            return 0
        print(f"kept {r['kept']} of {r['of']} lines")
        for x in r["deleted"]:
            print(f"  deleted L{x['line']:03d} [{talk.clock(x['t'])}] {x['text'][:90]}")
        for x in r["changed"]:
            print(f"  changed L{x['line']:03d} [{talk.clock(x['t'])}]\n    - {x['before']}\n    + {x['after']}")
        for x in r["notes"]:
            print(f"  note after L{x['after_line']:03d}: {x['text']}" if x["after_line"] else f"  note: {x['text']}")
        return 0
    if a.talk_cmd == "plan":
        words = read_json(os.path.join(folder, "words.json"))
        plan = talk.draft_plan(read(orig), read(md), words["words"], words.get("duration") or meta.get("duration"),
                               meta["source"], folder, clip_speech=talk.speech_span)
        path = os.path.join(folder, "plan.json")
        if os.path.exists(path) and not a.force:
            path = os.path.join(folder, "plan.draft.json")
        write_json(path, plan)
        print(f"{len(plan['ops'])} drops, {len(plan['todo'])} to decide -> {path}")
        for t in plan["todo"]:
            print(f"  todo {', '.join(t['lines'])}: {t.get('words', '')} {t['note'][:110]}")
        if plan["todo"]:
            print("Decide each todo item (move it into ops, adjusted, or delete it), then `jianjian talk assemble`.")
        return 0
    if a.talk_cmd == "assemble":
        plan_path = os.path.abspath(a.plan) if a.plan else os.path.join(folder, "plan.json")
        plan = read_json(plan_path)
        if plan.get("todo") and not a.force:
            die(f"{plan_path} still has {len(plan['todo'])} todo items: decide them (move into ops or delete) first")
        out = os.path.abspath(a.out) if a.out else unique_path(os.path.join(folder, "assembled.mov"))
        try:
            r = talk.assemble(plan, os.path.dirname(plan_path), out, a.crf, a.dry_run)
        except ValueError as e:
            die(str(e))
        print("\n".join(r["rows"]))
        print(f"{r['segments']} segments, {r['seconds']}s of {r['of']}s, {r['fps']} fps")
        if not a.dry_run:
            meta["assembled"] = out
            write_json(meta_path, meta)
            print(f"wrote {out}\nnext: jianjian talk verify {shlex.quote(folder)}")
        return 0
    if a.talk_cmd == "verify":
        out = os.path.abspath(a.assembled) if a.assembled else meta.get("assembled")
        if not out or not os.path.isfile(out):
            die("no assembled file: run `jianjian talk assemble` first, or give --assembled")
        segs = read_json(os.path.splitext(out)[0] + ".segments.json")
        cache = os.path.splitext(out)[0] + ".words.json"
        with __import__("contextlib").redirect_stdout(sys.stderr):
            words = talk.cached_words(out, cache, meta.get("language"))["words"]
        r = talk.verify(talk.kept_lines(read(md)), words, talk.cut_times(segs))
        write_json(os.path.join(folder, "verify.json"), r)
        near = [d for d in r["differences"] if d["near_cut"]]
        rest = [d for d in r["differences"] if not d["near_cut"]]
        fmt = lambda d: (f"  {talk.clock(d['t'])}.{int(d['t'] * 10) % 10} expected \"{d['expected']}\" "  # noqa: E731
                         f"heard \"{d['heard']}\"" + (f" ({d['cut_distance']}s from a cut)" if d["near_cut"] else ""))
        print(f"match {r['match']:.1%} with the kept lines; {len(near)} differences at a cut, {len(rest)} elsewhere")
        if near:
            print("At a cut (listen to these; fix the plan if a word is half there or missing):")
            print("\n".join(fmt(d) for d in near))
        if rest:
            print("Elsewhere (usually the recogniser; check names and numbers):")
            print("\n".join(fmt(d) for d in rest[:40]))
        return 0
    return 1


def cmd_frames(a) -> int:
    """Stills at chosen moments in one image, with their times."""
    from .clips import seconds
    from .frames import contact_sheet, even_times
    from .job import unique_path
    from .media import probe
    if not os.path.isfile(a.video):
        die(f"not found: {a.video}")
    try:
        times = [seconds(t) for t in a.times]
    except ValueError as e:
        die(f"times are seconds or m:ss: {e}")
    if a.count:
        times += even_times(probe(a.video).duration, a.count)
    if not times:
        die("give times (seconds or m:ss) or --count N")
    out = a.out or unique_path(os.path.splitext(os.path.abspath(a.video))[0] + "_frames.jpg")
    try:
        r = contact_sheet(a.video, times, out, a.width, a.cols)
    except ValueError as e:
        die(str(e))
    print(f"{r['frames']} frames ({r['cols']}x{r['rows']}) -> {r['file']}")
    return 0


def cmd_visuals(a) -> int:
    """Explainer visuals around a finished cut, as one HyperFrames page (visuals.py)."""
    from . import visuals as vz
    from .job import unique_path
    try:
        if a.vis_cmd == "new":
            edit = os.path.abspath(os.path.expanduser(a.edit))
            project = os.path.abspath(a.dir) if a.dir else edit.rstrip("/") + "_visuals"
            langs = [x.strip() for x in a.versions.split(",") if x.strip()] if a.versions else None
            r = vz.new_project(edit, project, a.template, a.subs, langs)
            print(f"{r['orientation']} visuals project: {project}"
                  + (f" ({' and '.join(langs)} versions)" if langs else "") + "\n"
                  f"Write scenes in {project}/scenes/ (examples: scenes/00_examples.html), then:\n"
                  f"jianjian visuals build {shlex.quote(project)} --until 30")
            return 0
        project = os.path.abspath(a.dir)
        if not os.path.isfile(os.path.join(project, "visuals.json")):
            die(f"{project} isn't a visuals project (no visuals.json): start with `jianjian visuals new <edit folder>`")
        cfg = read_json(os.path.join(project, "visuals.json"))
        todo = vz.versions(cfg)
        if a.version:
            if a.version not in todo:
                die(f"this project's versions are {', '.join(v for v in todo if v) or 'none'}")
            todo = [a.version]
        built = []
        for v in todo:
            r = vz.build_page(project, a.until, v)
            for w in r["warnings"]:
                log(f"WARNING: {w}")
            print(f"{(v + ': ') if v else ''}{len(r['scenes'])} scenes, {r['subtitles']} subtitles, "
                  f"{r['chapters']} chapters; {r['dur']:.2f}s of {r['total']:.2f}s -> {r['page']}")
            built.append(r)
        if not (a.vis_cmd == "build" and a.no_assets):
            vz.cut_assets([r["hf"] for r in built], built[0]["edit"], built[0]["dur"], built[0]["size"])
        if a.vis_cmd == "render":
            for r in built:
                stem = ("sample" if a.until else "visuals") + (f"_{r['version']}" if r["version"] else "")
                if a.out:
                    base, ext = os.path.splitext(os.path.abspath(a.out))
                    out = base + (f"_{r['version']}" if r["version"] and len(built) > 1 else "") + (ext or ".mp4")
                else:
                    out = unique_path(os.path.join(project, stem + ".mp4"))
                vz.render(r["hf"], out, r["edit"]["fps"])
                print(f"wrote {out}\ncheck it: jianjian frames {shlex.quote(out)} --count 6")
        return 0
    except vz.VisualsError as e:
        die(str(e))


def cmd_clips(a) -> int:
    """Cut a finished video into clips (series parts or highlights); see jianjian/clips.py."""
    from . import clips
    video = os.path.abspath(os.path.expanduser(a.video))
    if not os.path.isfile(video):
        die(f"video not found: {video}")
    specs = []
    try:
        for t in a.clip:
            specs.append(clips.parse_spec(t))
        if a.from_file:
            for d in read_json(a.from_file):
                spans = d["spans"] if isinstance(d["spans"], str) else ",".join(f"{x}-{y}" for x, y in d["spans"])
                specs.append(clips.parse_spec(f"{d['name']}={spans}"))
    except (ValueError, KeyError, TypeError) as e:
        die(f"clips: {e}")
    if not specs:
        die("give at least one clip: NAME=START-END[,START-END...] (or --from clips.json)")
    ff = find_ffmpeg()
    if not ff:
        die("clips needs ffmpeg (run setup.sh)")
    stem = os.path.splitext(os.path.basename(video))[0]
    out = os.path.abspath(os.path.expanduser(a.out or os.path.join(os.path.dirname(video), f"{stem}_clips")))
    try:
        if a.fps is None:
            from .media import output_fps, probe
            a.fps = output_fps(probe(video).fps)
        done = clips.run(video, specs, out, ff, ffmpeg_caps(ff), fps=a.fps, window=a.snap, prefix=a.prefix)
    except (ValueError, RuntimeError) as e:
        die(f"clips: {e}")
    log(f"{len(done)} clips in {out} (plan.json lists where each came from)")
    return 0 if all(d["ok"] for d in done) else 2


def cmd_doctor(a) -> int:
    ok = True
    print(f"jianjian {__version__}  python {sys.version.split()[0]}  mac={is_mac()}")
    ram = mac_ram_gb()
    print(f"RAM: {ram:.0f} GB" if ram else "RAM: unknown")
    for mod in ("faster_whisper", "av", "numpy", "opencc", "mlx_lm"):
        try:
            __import__(mod)
            print(f"  [ok] {mod}")
        except Exception as e:
            print(f"  [--] {mod}: {e}")
            ok = ok and mod not in ("faster_whisper", "av", "numpy")
    ff = find_ffmpeg()
    if ff:
        c = ffmpeg_caps(ff)
        print(f"ffmpeg: {c['path']}\n  {c['version']}\n  libass={c['libass']} videotoolbox={c['videotoolbox']} "
              f"libx264={c['libx264']}")
    else:
        print("ffmpeg: NOT FOUND (MP4 export disabled)")
    from . import kdenlive as kd
    app = kd.find_app()
    if app:
        ver = kd.app_version(app)
        print(f"Kdenlive: {app} {ver}".rstrip())
        warn = kd.crash_warning(ver, platform.mac_ver()[0]) if is_mac() else ""
        if warn:
            print(f"  WARNING: {warn}")
    else:
        print("Kdenlive: not installed (optional: only --project kdenlive needs it; brew install --cask kdenlive)")
    free = shutil.disk_usage(os.path.expanduser("~")).free / 1024 ** 3
    print(f"free disk: {free:.0f} GB")
    print(f"translation model for this machine: {pick_mt_model('auto')}")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jianjian", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("edit", help="edit a podcast recording")
    e.add_argument("input")
    e.add_argument("--out", help="output folder (default: <video folder>/<name>_edit)")
    e.add_argument("--brief", help="a confirmed brief.json to take the settings from (default: the one in the "
                                   "output folder, used when no --preset is given)")
    g = e.add_argument_group("pauses")
    g.add_argument("--preset", choices=list(PRESETS) + list(PRESET_ALIASES), default=None,
                   help="required (no default): " + ", ".join(PRESETS) + "; see `jianjian presets`")
    g.add_argument("--max-pause", type=float, help="shorten silences longer than this (s)")
    g.add_argument("--keep-pause", type=float, help="length a shortened silence keeps (s)")
    g.add_argument("--no-cut", action="store_true", help="keep the full length (subtitles only)")
    g.add_argument("--vad-threshold", type=float, default=0.5)
    g.add_argument("--cut-fillers", action="store_true",
                   help="also cut uh/um and stutter repeats; lists like/so/you know for review")
    g.add_argument("--fillers", help="reviewed fillers.json (cut flags decided); implies --cut-fillers")
    g.add_argument("--hook", type=parse_span, action="append", default=[], metavar="START-END",
                   help="cold open: play this source span first (seconds or m:ss; repeat for several, "
                        "played in the given order), then the edit from the start")
    g.add_argument("--hook-mode", choices=["teaser", "move"], default="teaser",
                   help="teaser (default): the hook also plays at its original place; move: only at the start")
    g.add_argument("--insert", type=parse_insert, action="append", default=[], metavar="AT=CLIP",
                   help="put a clip (e.g. a film scene) into the edit at this moment of the recording (seconds or "
                        "m:ss; a moment inside a cut snaps to the cut). It plays at normal speed with its own "
                        "sound, scaled to fit. Repeat for several clips")
    s = e.add_argument_group("subtitles")
    s.add_argument("--lang", default="auto", help="spoken language: auto | zh | en")
    s.add_argument("--subs", choices=["bi", "zh", "en", "none"], default="bi")
    s.add_argument("--whisper-model", default="large-v3-turbo")
    s.add_argument("--translator", choices=["mlx", "none"], default="mlx")
    s.add_argument("--mt-model", default="auto", help="auto | large | small | <mlx model repo>")
    s.add_argument("--glossary", help="term list: JSON {src: dst} or 'src = dst' lines")
    s.add_argument("--translations", help="JSON of translations to import (e.g. from your coding agent)")
    s.add_argument("--cues", help="use an edited cues.json instead of rebuilding from the transcript")
    s.add_argument("--retranslate", action="store_true")
    s.add_argument("--cards", help="explainer cards JSON: [{at, duration, title, text}] (source seconds)")
    s.add_argument("--animations", help="explainer animations JSON: [{html, from, to, beats}] (source seconds); "
                                        "each html is a HyperFrames composition, see skill/SKILL.md")
    s.add_argument("--sub-style", choices=["outline", "box", "bold"], default="outline",
                   help="subtitle look: outline (white, thin outline; default), box (on a dark box, for busy "
                        "pictures), bold (bigger and bold, the short-video look)")
    s.add_argument("--sub-order", choices=["zh", "en"], default="zh",
                   help="bilingual subtitles: which language is the first, larger line (default zh)")
    s.add_argument("--max-chars", type=float, default=None,
                   help="max Chinese characters per subtitle line (default: what fits the style and orientation, "
                        "e.g. 20 horizontal, 16 vertical)")
    s.add_argument("--redo-asr", action="store_true", help="ignore cached VAD/transcript")
    j = e.add_argument_group("editor project (optional)")
    j.add_argument("--project", choices=["none", "kdenlive"], default="none",
                   help="also write a project to adjust the edit in a video editor (default: none, only the MP4)")
    j.add_argument("--project-name", "--draft-name", dest="project_name", help="name of the Kdenlive project")
    j.add_argument("--no-draft", action="store_true", help=argparse.SUPPRESS)  # the default now; kept for old scripts
    r = e.add_argument_group("export")
    r.add_argument("--no-render", action="store_true")
    r.add_argument("--no-burn", dest="burn", action="store_false", help="don't burn subtitles into the MP4")
    r.add_argument("--soft-subs", action="store_true", help="also embed selectable subtitle tracks")
    r.add_argument("--encoder", default="auto", help="auto | h264_videotoolbox | libx264")
    r.add_argument("--fps", type=int, default=None, choices=[24, 25, 30, 48, 50, 60],
                   help="frame rate of the edit (default: the source's, e.g. 30 or 60)")
    r.add_argument("--speed", type=float, default=1.0,
                   help="play the whole edit faster, pitch kept (e.g. 1.05; above ~1.15 sounds rushed)")
    r.add_argument("--font", default="", help="subtitle font for the MP4 (default PingFang SC)")
    r.add_argument("--loudness", default="auto",
                   help="normalise the MP4 to this loudness in LUFS (true peak -1.5 dBTP), or 'off'; "
                        "auto: -14 with --preset shorts, otherwise off (the report always gives the loudness)")
    e.set_defaults(func=cmd_edit)

    pr = sub.add_parser("presets", help="list the pause presets")
    pr.set_defaults(func=lambda _a: print(preset_table()) or 0)

    c = sub.add_parser("clips", help="cut a finished video into clips (series parts or highlights)")
    c.add_argument("video")
    c.add_argument("clip", nargs="*", metavar="NAME=START-END[,START-END...]",
                   help="one clip per argument; times in seconds or [h:]m:ss; several spans are joined")
    c.add_argument("--from", dest="from_file", help='JSON list of {"name": ..., "spans": [[start, end], ...]}')
    c.add_argument("--out", help="output folder (default: <video folder>/<name>_clips)")
    c.add_argument("--snap", type=float, default=0.25,
                   help="move each edge to the quietest frame within this many seconds (0 = exact times)")
    c.add_argument("--prefix", default="", help="file name prefix, e.g. ep01_")
    c.add_argument("--fps", type=int, default=None, help="default: the video's own frame rate")
    c.set_defaults(func=cmd_clips)

    d = sub.add_parser("doctor", help="check the environment")
    d.set_defaults(func=cmd_doctor)

    it = sub.add_parser("intake", help="before an edit: facts about the videos and the questions to ask (JSON)")
    it.add_argument("videos", nargs="+")
    it.add_argument("--answers", help="answers already known (JSON), e.g. from a planning tool")
    it.add_argument("--no-detect", action="store_true", help="don't detect the spoken language (no model load)")
    it.set_defaults(func=cmd_intake)

    br = sub.add_parser("brief", help="answers -> brief.json and the confirmation sheet; --confirm records the OK")
    br.add_argument("videos", nargs="*")
    br.add_argument("--answers", help="the user's answers (JSON: type, platforms, clean, subtitles; optional speed)")
    br.add_argument("--known", help="answers already known from a planning tool (default: a brief_answers.json "
                                    "next to the videos)")
    br.add_argument("--language", choices=["zh", "en", "mixed"], help="spoken language, if intake detected it")
    br.add_argument("--ui-lang", choices=["zh", "en"], default="zh", help="language of the confirmation sheet")
    br.add_argument("--out", help="output folder (default: <video folder>/<name>_edit)")
    br.add_argument("--confirm", metavar="BRIEF", help="record the user's OK on this brief (file or output folder)")
    br.set_defaults(func=cmd_brief)

    fr = sub.add_parser("frames", help="stills at chosen moments, tiled into one image with their times")
    fr.add_argument("video")
    fr.add_argument("times", nargs="*", help="seconds or m:ss")
    fr.add_argument("--count", type=int, help="also N moments evenly spread over the video")
    fr.add_argument("-o", "--out", help="image file (default: <video>_frames.jpg, a new name if it exists)")
    fr.add_argument("--width", type=int, default=480, help="width of each still (default 480)")
    fr.add_argument("--cols", type=int, help="stills per row (default up to 4)")
    fr.set_defaults(func=cmd_frames)

    vs = sub.add_parser("visuals", help="explainer visuals around a finished cut (HyperFrames)")
    vss = vs.add_subparsers(dest="vis_cmd", required=True)
    v1 = vss.add_parser("new", help="start a visuals project from a jianjian edit folder")
    v1.add_argument("edit", help="the edit's output folder (made with --no-burn)")
    v1.add_argument("--dir", help="project folder (default: <edit folder>_visuals)")
    v1.add_argument("--template", default="plain", help="template name or folder (default: plain)")
    v1.add_argument("--subs", choices=["zh", "en", "bi", "none"], default="zh",
                    help="subtitles drawn on the page (one version)")
    v1.add_argument("--versions", help="one video per language, subtitles and page text both in it: en,zh "
                                       "(the edit needs --subs bi)")
    for name, hlp in (("build", "write hf/index.html (and the speaker and sound assets)"),
                      ("render", "build, then render the MP4 with HyperFrames")):
        v = vss.add_parser(name, help=hlp)
        v.add_argument("dir", help="the visuals project folder")
        v.add_argument("--until", type=float, help="only the first N seconds (a sample)")
        v.add_argument("--version", choices=["en", "zh"], help="only this language version")
        if name == "build":
            v.add_argument("--no-assets", action="store_true", help="only the page, keep the cut assets")
        else:
            v.add_argument("-o", "--out", help="output MP4 (default: sample.mp4 / visuals.mp4, a new name if it exists)")
    vs.set_defaults(func=cmd_visuals)

    tk = sub.add_parser("talk", help="a scripted solo talk: transcript to mark, plan, assemble, verify")
    ts = tk.add_subparsers(dest="talk_cmd", required=True)
    t1 = ts.add_parser("transcript", help="transcribe stretch by stretch; write transcript.md to mark")
    t1.add_argument("video")
    t1.add_argument("--dir", help="folder for the talk files (default: <video>_talk next to it)")
    t1.add_argument("--lang", choices=["zh", "en"], help="spoken language (default: detected)")
    t1.add_argument("--english", action="store_true", help="English instructions at the top of transcript.md")
    t1.add_argument("--model", default="turbo", help="Whisper model (default turbo = large-v3-turbo)")
    for name, hlp in (("diff", "what the speaker deleted, changed and wrote"),
                      ("plan", "draft plan.json from the speaker's edit (plan.draft.json if plan.json exists)"),
                      ("assemble", "cut the takes: assembled.mov (a new name if it exists)"),
                      ("verify", "transcribe the assembled file and compare it with the kept lines")):
        t = ts.add_parser(name, help=hlp)
        t.add_argument("dir", help="the talk folder (or the video: its <video>_talk folder)")
        if name == "diff":
            t.add_argument("--json", action="store_true")
        if name == "plan":
            t.add_argument("--force", action="store_true", help="overwrite plan.json")
        if name == "assemble":
            t.add_argument("--plan", help="plan file (default: plan.json in the folder)")
            t.add_argument("--out", help="output file (default: assembled.mov in the folder)")
            t.add_argument("--dry-run", action="store_true", help="print the cut table, don't encode")
            t.add_argument("--crf", type=int, default=14, help="x264 quality: 14 near-lossless; 18 about 40%% smaller")
            t.add_argument("--force", action="store_true", help="assemble even with todo items left")
        if name == "verify":
            t.add_argument("--assembled", help="the assembled file (default: the last one assembled)")
    tk.set_defaults(func=cmd_talk)

    rr = sub.add_parser("rerun", help="run an edit again with the arguments it used (from its job.json)")
    rr.add_argument("job", help="the edit's output folder, or its job.json")
    rr.set_defaults(func=cmd_rerun)

    a = p.parse_args(argv)
    a.argv = list(sys.argv[1:] if argv is None else argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
