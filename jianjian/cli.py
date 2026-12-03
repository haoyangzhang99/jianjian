"""jianjian — podcast -> Kdenlive / Jianying pipeline.

    jianjian edit VIDEO [options]     full job: pauses, bilingual subtitles, Kdenlive project, MP4
    jianjian clips VIDEO NAME=A-B ... cut a finished video into clips (series parts, highlights)
    jianjian doctor                   check the environment
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
from typing import Optional

from . import __version__
from .cuts import (PRESET_ALIASES, PRESETS, CutSettings, TimeMap, apply_hooks, apply_inserts, keep_ranges_from_cuts,
                   plan, preset_table, stats)
from .job import JOB_VERSION, apply_patch, edit_inputs, fingerprint, unique_path
from .job import changed as file_changed
from .media import HDR_TRANSFERS
from .render import QUIET_LUFS
from .subs import Cue, CueSettings, build_cues, remap, write_ass, write_srt
from .util import (die, find_ffmpeg, ffmpeg_caps, fmt_dur, is_mac, log, mac_ram_gb, read_json,
                   set_log_file, write_json)


def _default_font() -> str:
    return "PingFang SC" if is_mac() else "Noto Sans CJK SC"


def _parse_glossary(path: str) -> dict:
    if not path:
        return {}
    if path.endswith(".json"):
        return read_json(path)
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def _map_path(p: str, maps) -> str:
    """Translate a local path to the path Jianying will see (only needed when running in a VM)."""
    for m in maps or []:
        frm, to = m.split("=", 1)
        if p.startswith(frm):
            return to + p[len(frm):]
    return p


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


def _pick_editor(choice: str, drafts_root: str = "") -> str:
    """--editor auto: a Kdenlive project, or a Jianying draft when only Jianying is installed."""
    if choice != "auto":
        return choice
    from . import draft as jd
    from .kdenlive import find_app
    if find_app():
        return "kdenlive"
    try:
        jd.find_drafts_root(drafts_root)
    except FileNotFoundError:
        log("NOTE: Kdenlive isn't installed; writing a Kdenlive project anyway (brew install --cask kdenlive)")
        return "kdenlive"
    log("NOTE: Kdenlive isn't installed but Jianying is; making a Jianying draft (--editor kdenlive to override)")
    return "jianying"


def _pick_mt_model(arg: str) -> str:
    from .translate import DEFAULT_MODELS
    if arg and arg != "auto":
        return DEFAULT_MODELS.get(arg, arg)
    ram = mac_ram_gb() or 8
    return DEFAULT_MODELS["large" if ram >= 15.5 else "small"]


def cmd_edit(a) -> int:
    t_start = time.time()
    if not 0.5 <= a.speed <= 2.0:
        die("--speed must be between 0.5 and 2.0")
    if not (a.preset or a.no_cut or (a.max_pause and a.keep_pause)):
        die("choose how tightly to cut pauses — there is no default, the right pace depends on the "
            "video:\n" + preset_table() + "\nUse --preset NAME, or --max-pause S --keep-pause S, or --no-cut.")
    a.preset = PRESET_ALIASES.get(a.preset, a.preset)
    src = os.path.abspath(os.path.expanduser(a.input))
    if not os.path.isfile(src):
        die(f"input not found: {src}")
    stem = os.path.splitext(os.path.basename(src))[0]
    out = os.path.abspath(os.path.expanduser(a.out or os.path.join(os.path.dirname(src), f"{stem}_edit")))
    work = os.path.join(out, "work")
    os.makedirs(work, exist_ok=True)
    set_log_file(os.path.join(work, "run.log"))
    log(f"jianjian {__version__} — job for {src}")
    log(f"output folder: {out}")
    report = {"input": src, "output_dir": out, "version": __version__, "stages": {}}
    job = {"job_version": JOB_VERSION, "jianjian": __version__, "cmd": "edit", "cwd": os.getcwd(),
           "argv": getattr(a, "argv", None), "started": time.strftime("%Y-%m-%d %H:%M:%S"),
           "inputs": [fingerprint(p) for p in edit_inputs(a) if os.path.isfile(p)]}
    write_json(os.path.join(out, "job.json"), job)

    # 1. probe
    from .media import probe
    info = probe(src)
    write_json(os.path.join(work, "media.json"), info.to_dict())
    log(f"media: {fmt_dur(info.duration)}, {info.width}x{info.height} @ {info.fps:.2f} fps, "
        f"audio={'yes' if info.has_audio else 'NO'}"
        + (f", stored rotated {info.rotation}° (frames are turned upright)" if info.rotation else "")
        + (f", {info.hdr} HDR (mapped to SDR in the MP4)" if info.hdr else ""))
    if not info.has_audio:
        die("input has no audio stream")
    if abs(info.video_start - info.audio_start) > 0.05:
        log(f"WARNING: video/audio stream start offset {info.video_start - info.audio_start:+.3f}s in source")
    report["media"] = info.to_dict()

    # 2. audio + VAD + transcript (cached)
    from . import asr
    audio = asr.load_audio(src)
    source = fingerprint(src)
    vad_path = os.path.join(work, "vad.json")
    cached = read_json(vad_path) if os.path.exists(vad_path) and not a.redo_asr else None
    if isinstance(cached, dict) and not file_changed(cached.get("source"), src) and cached.get("threshold") == a.vad_threshold:
        vad = [tuple(x) for x in cached["regions"]]
        log(f"VAD: reusing {len(vad)} regions from cache")
    else:  # none yet, another source file, or a cache from before source checks (a bare list): cheap to redo
        if isinstance(cached, dict) and file_changed(cached.get("source"), src):
            log("source file changed since the cached analysis (size or date): analysing it again")
        vad = asr.run_vad(audio, threshold=a.vad_threshold)
        write_json(vad_path, {"source": source, "threshold": a.vad_threshold, "regions": vad})
    patch_path = os.path.join(work, "transcript.patch.json")
    patch = read_json(patch_path) if os.path.exists(patch_path) else []
    tr = _transcript(asr, audio, vad, a, work, src, source, patch, verbatim=False)
    report["transcript"] = {"language": tr["language"], "model": tr["model"], "words": len(tr["words"]),
                            "seconds": tr.get("seconds"), "gaps": tr["gaps"], "patch": tr.get("patch")}

    # 3. filler words (optional): a second, verbatim transcript keeps "uh/um" with timestamps
    fill_spans, protect, cands, vw = [], list(tr["words"]), None, None
    if (a.cut_fillers or a.fillers) and not a.no_cut:
        from . import fillers as fl
        vt = _transcript(asr, audio, vad, a, work, src, source, patch, verbatim=True)
        report["transcript"]["verbatim_patch"] = vt.get("patch")
        vw = vt["words"]
        if a.fillers:
            cands = fl.load_review(read_json(a.fillers), vw)
            log(f"fillers: loaded {len(cands)} reviewed candidates from {a.fillers}")
        else:
            cands = fl.detect(vw)
            # content-cut suggestions (preamble, logistics, restarts ...): for review, never cut here
            from .content import suggest
            cands += [{"words": c["words"], "kind": "content", "cut": False, "reason": c["reason"]} for c in suggest(vw)]
            cands.sort(key=lambda c: c["words"][0])
            for k, c in enumerate(cands):
                c["id"] = k + 1
        write_json(os.path.join(out, "fillers.json"), fl.describe(cands, vw))
        fl.write_review_md(os.path.join(out, "fillers_review.md"), cands, vw)
        fill_spans = fl.spans(cands, vw, a.fps, audio=audio)
        gone = fl.cut_word_indices(cands)
        protect += [w for i, w in enumerate(vw) if i not in gone]
        kinds = {}
        for c in cands:
            if c["cut"]:
                kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        fsec = sum(b - a_ for a_, b in fill_spans)
        log(f"fillers: cutting {sum(kinds.values())} of {len(cands)} candidates {kinds}, {fsec:.1f}s; "
            f"review list: fillers_review.md")
        content = [c for c in fl.describe(cands, vw) if c["kind"] == "content"]
        if content:
            log(f"content: {len(content)} cut suggestions for review ({sum(c['end'] - c['start'] for c in content):.0f}s; "
                f"{sum(1 for c in content if c['cut'])} approved), see fillers_review.md")
        report["fillers"] = {"candidates": len(cands), "cut": kinds, "seconds": round(fsec, 1),
                             "reviewed": bool(a.fillers),
                             "content_suggested": len(content), "content_cut": sum(1 for c in content if c["cut"])}

    # 4. cut plan
    mp, kp, _ = PRESETS.get(a.preset, (None, None, ""))
    cs = CutSettings(max_pause=a.max_pause or mp or 0.9, keep_pause=a.keep_pause or kp or 0.45, fps=a.fps)
    preset = "no cuts" if a.no_cut else a.preset or "custom"
    if a.no_cut:
        log("pause preset: no cuts (--no-cut: full length, subtitles only)")
        keeps = keep_ranges_from_cuts([], info.duration, a.fps)
        speech, cuts = [], []
    else:
        log(f"pause preset: {preset} (pauses > {cs.max_pause}s -> {cs.keep_pause}s)")
        speech, cuts, keeps = plan(vad, protect, info.duration, cs, fill_spans)
        # keep every cut out of audible sound: edges move to quiet points (see edges.py)
        from .edges import Loudness, edges_in_sound, refine_cuts
        loud = Loudness(audio)
        before = edges_in_sound(cuts, loud)
        cuts, est = refine_cuts(cuts, fill_spans, loud, a.fps)
        keeps = keep_ranges_from_cuts(cuts, info.duration, a.fps)
        est.update(edges_in_sound_before=before, edges_in_sound=edges_in_sound(cuts, loud))
        log(f"cut edges: {est['edges_in_sound_before']} of {2 * est['cuts']} were in audible sound -> "
            f"{est['edges_in_sound']} now; {est['moved']} cuts moved to quiet edges, {est['split']} split "
            f"around a sound, {est['valley']} glued fillers cut at a valley, {est['dropped']} dropped "
            f"(no quiet point: pause kept, or a glued filler left in)")
        if est["edges_in_sound"]:
            log(f"WARNING: {est['edges_in_sound']} cut edges still sit in audible sound; listen to those cuts")
    if a.hook:
        # cold open: the hook spans play first, then the edit from the start (cuts.apply_hooks)
        opener = sum(max(0.0, min(k.src_end, h1) - max(k.src_start, h0)) for h0, h1 in a.hook for k in keeps)
        try:
            keeps = apply_hooks(keeps, a.hook, a.fps, move=a.hook_mode == "move")
        except ValueError as e:
            die(f"--hook: {e}")
        log(f"hook: cold open of {len(a.hook)} span(s), {opener:.1f}s, "
            f"{'moved from' if a.hook_mode == 'move' else 'also kept at'} its original place")
        report["hook"] = {"spans": [list(h) for h in a.hook], "mode": a.hook_mode, "seconds": round(opener, 3)}
        for h0, h1 in a.hook:
            for w in tr["words"]:
                for t, which in ((h0, "start"), (h1, "end")):
                    if float(w["s"]) + 0.02 < t < float(w["e"]) - 0.02:
                        log(f"NOTE: hook {which} {t:.2f}s falls inside the word {w['w'].strip()!r} "
                            f"({w['s']:.2f}-{w['e']:.2f}s); use word or cue times from original-timeline.srt")
    insert_media = []  # (path, MediaInfo) of the converted clips that media 1, 2, ... refer to
    if a.insert:
        # clips put into the edit (a film scene the speakers talk about): converted to fit, see inserts.py
        from .inserts import loudness, prepare
        ff = find_ffmpeg()
        if not ff:
            die("--insert needs ffmpeg (run setup.sh)")
        lpath = os.path.join(work, "loudness.json")
        ld = read_json(lpath) if os.path.exists(lpath) else {}
        if ld.get("src") != src or ld.get("size") != os.path.getsize(src):
            lufs, peak = loudness(ff, src)
            ld = {"src": src, "size": os.path.getsize(src), "lufs": lufs, "peak": peak}
            write_json(lpath, ld)
        idir = os.path.join(out, "inserts")
        os.makedirs(idir, exist_ok=True)
        enc = "libx264" if ffmpeg_caps(ff).get("libx264") else "h264_videotoolbox"
        report["inserts"], lengths = [], []
        for n, (at, clip) in enumerate(a.insert, 1):
            dest = os.path.join(idir, f"{n}_{os.path.splitext(os.path.basename(clip))[0]}.mp4")
            try:
                mi, done = prepare(ff, clip, dest, info.width, info.height, a.fps, a.speed, ld.get("lufs"), encoder=enc)
            except (ValueError, RuntimeError) as e:
                die(f"--insert: {e}")
            insert_media.append((dest, mi))
            lengths.append(min(done["frames"], int(mi.duration * a.fps + 1e-6)) / a.fps)
            report["inserts"].append({"at": at, "file": dest, **done})
        try:
            keeps = apply_inserts(keeps, [(at, n) for (at, _), n in zip(a.insert, lengths)], a.fps)
        except ValueError as e:
            die(f"--insert: {e}")
        for k in keeps:
            if k.media:
                r = report["inserts"][k.media - 1]
                r["edit_time"], r["edit_seconds"] = round(k.tl_start / a.speed, 2), round(k.dur / a.speed, 2)
                log(f"insert: {os.path.basename(r['clip'])} plays at {fmt_dur(r['edit_time'])} in the edit "
                    f"({r['edit_seconds']:.1f}s, {r['gain_db']:+.1f} dB)")
    st = stats(keeps, info.duration, a.fps)
    write_json(os.path.join(out, "cuts.json"), {
        "settings": cs.to_dict(), "stats": st,
        "keep_ranges": [[round(k.src_start, 4), round(k.src_end, 4), round(k.tl_start, 4)] + ([k.media] if k.media else [])
                        for k in keeps],
        "removed": [[round(x, 3), round(y, 3)] for x, y in cuts]})
    log(f"cuts: removed {st['num_cuts']} pauses/fillers, {st['removed_seconds']:.1f}s "
        f"({st['removed_percent']}%), {fmt_dur(st['source_duration'])} -> {fmt_dur(st['edited_duration'])}")
    report["cuts"] = {"preset": preset, "settings": cs.to_dict(), **st}
    if not a.no_cut:
        report["cuts"]["edges"] = est
    tmap = TimeMap(keeps)
    # B-roll: places where a speaker asks for something to be shown ("put the clip here")
    from .content import broll_markers
    report["broll"] = [{**m, "edit_time": round(tmap.to_timeline(m["start"]) / a.speed, 2)} for m in broll_markers(tr["words"], *([vw] if vw else []))]
    for m in report["broll"]:
        log(f"B-roll: insert point at {fmt_dur(m['edit_time'])} in the edit: {m['text'][:70]!r}")

    # 4. cues (+ reuse translations from a previous run of the same transcript)
    cues_path = os.path.join(out, "cues.json")
    if a.cues:
        cues = [Cue(**{k: v for k, v in d.items() if k in Cue.__dataclass_fields__}) for d in read_json(a.cues)]
        log(f"cues: loaded {len(cues)} edited cues from {a.cues}")
    else:
        cues = build_cues(tr["words"], CueSettings(max_units=a.max_chars))
    if cands:
        # subtitles say what the edit says: cut repeats / discourse words / restarts leave the text
        from .fillers import strip_from_cues
        changed, flag = strip_from_cues(cues, cands, vw)
        cues = [c for c in cues if c.text.strip()]
        log(f"subtitles: removed cut filler words from {len(changed)} lines")
        if flag:
            log(f"subtitles: CHECK the Chinese of lines {flag}: it may still translate a cut filler")
        report.setdefault("fillers", {})["subtitle_lines_changed"] = len(changed)
        report["fillers"]["check_translation"] = flag
    if not a.cues and os.path.exists(cues_path) and not a.retranslate:
        # reuse translations of lines whose final text is unchanged (cues.json holds the text after
        # filler words were removed, so match after that step: matching before it missed ~40% of the
        # lines and translated them again on every run)
        old = {(d["start"], d["text"]): d.get("translation", "") for d in read_json(cues_path)}
        reused = 0
        for c in cues:
            t = old.get((c.start, c.text))
            if t:
                c.translation, reused = t, reused + 1
        if reused:
            log(f"cues: reused {reused} translations from previous run")
    nz = sum(1 for c in cues if c.lang == "zh")
    log(f"cues: {len(cues)} subtitle lines ({nz} Chinese, {len(cues) - nz} English)")

    # 5. translation
    tracks = {"bi": ("zh", "en"), "zh": ("zh",), "en": ("en",), "none": ()}[a.subs]
    need = [c for c in cues if not c.translation and ((c.lang == "zh" and "en" in tracks) or
                                                       (c.lang == "en" and "zh" in tracks))]
    if a.translations:
        from .translate import apply_translation_file
        n = apply_translation_file(cues, a.translations)
        log(f"translations: imported {n} from {a.translations}")
        need = [c for c in need if not c.translation]
    if need and a.translator == "mlx":
        from .translate import translate_cues
        try:
            report["translation"] = translate_cues(need, _pick_mt_model(a.mt_model),
                                                   glossary=_parse_glossary(a.glossary))
        except ImportError as e:
            log(f"WARNING: translation skipped, mlx-lm not available ({e})")
            report["translation"] = {"skipped": str(e)}
    elif need:
        log(f"translation: skipped ({len(need)} lines left untranslated; translator={a.translator})")
        report["translation"] = {"skipped": "translator=none", "untranslated": len(need)}
    write_json(cues_path, [c.to_dict() for c in cues])

    # 6. timeline subtitles (on the final timeline: edited, then sped up by --speed)
    tl_cues = remap(cues, tmap)
    if a.speed != 1.0:
        for c in tl_cues:
            c.tl_start, c.tl_end = c.tl_start / a.speed, c.tl_end / a.speed
        log(f"speed: {a.speed}x (pitch kept) -> {fmt_dur(tmap.edited_duration / a.speed)}")
        report["speed"] = a.speed
        if a.speed > 1.15:
            log("NOTE: above ~1.15x speech starts to sound rushed")
    for k in keeps:  # keep subtitles off inserted clips (a line ending right at a clip showed on its first frame)
        if k.media:
            a0, b0 = k.tl_start / a.speed, k.tl_end / a.speed
            for c in tl_cues:
                if not (c.tl_start < b0 + 0.04 and a0 - 0.04 < c.tl_end):
                    continue
                if min(c.tl_end, b0) - max(c.tl_start, a0) > 0.1:
                    log(f"NOTE: subtitle {c.text[:40]!r} runs into the clip inserted at {fmt_dur(a0)}; "
                        f"put the clip at a sentence end")
                if c.tl_start < a0:
                    c.tl_end = a0 - 0.04
                else:
                    c.tl_start = max(c.tl_start, b0 + 0.04)
            tl_cues = [c for c in tl_cues if c.tl_end - c.tl_start >= 0.1]
    write_srt(os.path.join(out, f"{stem}.zh.srt"), tl_cues, "zh")
    write_srt(os.path.join(out, f"{stem}.en.srt"), tl_cues, "en")
    write_srt(os.path.join(out, f"{stem}.bilingual.srt"), tl_cues, "bi")
    write_srt(os.path.join(out, f"{stem}.original-timeline.srt"), cues, "bi", timeline=False)
    ass_path = os.path.join(out, f"{stem}.bilingual.ass")
    order = tuple(t for t in ("zh", "en") if t in tracks)
    cards = []
    if a.cards:
        from .cards import load_cards
        cards = load_cards(a.cards, tmap)
        for cd in cards:
            cd["tl_start"], cd["tl_end"] = cd["tl_start"] / a.speed, cd["tl_end"] / a.speed
        log(f"cards: {len(cards)} explainer cards from {a.cards}")
    anims = []  # (rendered clip, MediaInfo, first frame, end frame) on the final timeline
    holds = []  # per animation: runs to the end of the video, so the MP4 holds its last frame
    if a.animations:
        from .animations import find_npx, load_animations, render_animation
        npx = find_npx()
        if not npx:
            die("--animations needs Node.js 22+ (npx) for HyperFrames: brew install node")
        try:
            placed = load_animations(a.animations, tmap, tr["words"], a.fps, a.speed)
        except (ValueError, FileNotFoundError) as e:
            die(f"--animations: {e}")
        for an in placed:
            try:
                mov = render_animation(an, out, work, info.width, info.height, a.fps, npx)
            except (ValueError, RuntimeError) as e:
                die(f"--animations: {e}")
            anims.append((mov, probe(mov), an["f0"], an["f1"]))
            holds.append(an["to_end"])
        log(f"animations: {len(anims)} from {a.animations}: " + ", ".join(
            f"{fmt_dur(f0 / a.fps)}-{fmt_dur(f1 / a.fps)}" for _m, _i, f0, f1 in anims))
        report["animations"] = [{"file": m, "start": round(f0 / a.fps, 3), "end": round(f1 / a.fps, 3)}
                                for m, _i, f0, f1 in anims]
    write_ass(ass_path, tl_cues, info.width, info.height, a.font or _default_font(), order=order, cards=cards)
    report["subtitles"] = {"lines": len(tl_cues), "zh": sum(1 for c in tl_cues if c.zh),
                           "en": sum(1 for c in tl_cues if c.en)}

    # 7. editor project: Kdenlive (default), or a Jianying draft
    editor = "" if a.no_draft else _pick_editor(a.editor, a.drafts_root)
    if editor == "kdenlive":
        from . import kdenlive as kd
        from .validate import check_project
        name = kd.free_name(out, a.draft_name or f"{stem}_auto_{time.strftime('%m%d-%H%M')}")
        project = kd.build_project(
            out, name, info, _map_path(src, a.path_map), keeps, a.fps, ass_path=ass_path if order or cards else "",
            speed=a.speed, inserts=[(_map_path(p, a.path_map), m) for p, m in insert_media],
            animations=[(_map_path(m, a.path_map), i, f0, f1) for m, i, f0, f1 in anims])
        chk = check_project(project, keeps, a.fps, speed=a.speed,
                            local_media=[src] + [p for p, _ in insert_media] + [m for m, *_ in anims],
                            animations=len(anims), subtitles=bool(order or cards))
        report["kdenlive"] = {"name": name, "file": project, "check": chk}
        log(f"Kdenlive project check: {'OK' if chk['ok'] else 'PROBLEMS: ' + '; '.join(chk['problems'])}")
    from . import draft as jd
    from .validate import check_draft
    if editor == "jianying":
        name = a.draft_name or f"{stem}_auto_{time.strftime('%m%d-%H%M')}"
        try:
            root = jd.find_drafts_root(a.drafts_root)
        except FileNotFoundError as e:
            root = ""
            log(f"WARNING: {e}; the draft will only be written to the output folder")
        if root and not a.no_install:  # rename on a clash only when we will install next to it
            base, n = name, 2
            while os.path.exists(os.path.join(root, name)):
                name, n = f"{base}_{n}", n + 1
        staging = os.path.join(out, "jianying_draft")
        rec_media, rec_root = _map_path(src, a.path_map), _map_path(root or staging, a.path_map)
        rec_inserts = [(_map_path(p, a.path_map), m) for p, m in insert_media]
        staged = jd.build_draft(staging, name, info, rec_media, keeps, tl_cues, a.fps,
                                final_root=rec_root, tracks=order, cards=cards, speed=a.speed, inserts=rec_inserts,
                                animations=[(_map_path(m, a.path_map), i, f0, f1) for m, i, f0, f1 in anims])
        chk = check_draft(staged, keeps, a.fps, rec_media, local_media=src, speed=a.speed,
                          insert_paths=[p for p, _ in rec_inserts],
                          animations=[_map_path(m, a.path_map) for m, *_ in anims])
        report["draft"] = {"name": name, "staged": staged, "check": chk}
        log(f"draft check: {'OK' if chk['ok'] else 'PROBLEMS: ' + '; '.join(chk['problems'])}")
        if root and chk["ok"] and not a.no_install:
            report["draft"]["installed"] = jd.install_draft(staged, root)
        elif root and not chk["ok"]:
            log("draft NOT installed into Jianying because validation failed")

    # 8. MP4 render
    if not a.no_render:
        from .render import render
        from .validate import check_render
        ff = find_ffmpeg()
        if not ff:
            log("WARNING: no ffmpeg found; skipping MP4 render (run setup.sh or install ffmpeg)")
        else:
            caps = ffmpeg_caps(ff)
            mp4 = unique_path(os.path.join(out, f"{stem}_edited.mp4"))  # never overwrite an earlier MP4
            srts = [(os.path.join(out, f"{stem}.{t}.srt"), t) for t in order] if a.soft_subs else []
            want_burn = a.burn and bool(order)
            if want_burn and not caps["libass"]:
                log("NOTE: this ffmpeg has no libass; adding subtitles as selectable tracks instead of burning in")
                srts = [(os.path.join(out, f"{stem}.{t}.srt"), t) for t in order]
            target_lufs = _loudness_target(a.loudness, a.preset)
            r = render(src, mp4, keeps, info, caps, fps=a.fps, ass_path=ass_path if want_burn else None,
                       srt_tracks=srts, encoder=a.encoder, speed=a.speed, inserts=insert_media,
                       animations=[(m, f0 / a.fps, hold) for (m, _i, f0, _f1), hold in zip(anims, holds)],
                       loudness=target_lufs)
            from .inserts import loudness as measure_loudness
            r["loudness"] = dict(zip(("lufs", "true_peak"), measure_loudness(ff, mp4)))
            if r["loudness"]["lufs"] is not None and r["loudness"]["lufs"] < QUIET_LUFS and target_lufs is None:
                log(f"WARNING: the MP4 is quiet ({r['loudness']['lufs']:.1f} LUFS); for a feed, add --loudness -14")
            probes = [c.tl_start for c in tl_cues][:: max(1, len(tl_cues) // 8)][:8]
            probes += [k.tl_start / a.speed + 1.0 for k in keeps if k.media]  # inside each inserted clip
            vr = check_render(mp4, audio, keeps, a.fps, sorted(probes), speed=a.speed, ffmpeg=ff,
                              insert_audio=[asr.load_audio(p) for p, _ in insert_media],
                              size=(info.width, info.height))
            r["check"] = vr
            report["render"] = {"file": mp4, **r}
            log(f"render check: {'OK' if vr['ok'] else 'PROBLEMS: ' + '; '.join(vr['problems'])}; "
                f"sync probes: " + ", ".join(f"{p['offset_ms']:+.0f}ms" for p in vr["sync_probes"]))

    report["total_seconds"] = round(time.time() - t_start, 1)
    job["outputs"] = {"mp4": report.get("render", {}).get("file"), "report": os.path.join(out, "report.md")}
    write_json(os.path.join(out, "job.json"), job)
    report["job"] = job
    write_json(os.path.join(out, "report.json"), report)
    _write_report_md(os.path.join(out, "report.md"), report)
    log(f"done in {fmt_dur(report['total_seconds'])}. Report: {os.path.join(out, 'report.md')}")
    ok = report.get("draft", {}).get("check", {}).get("ok", True) and \
        report.get("kdenlive", {}).get("check", {}).get("ok", True) and \
        report.get("render", {}).get("check", {}).get("ok", True)
    return 0 if ok else 2


def _transcript(asr, audio, vad, a, work: str, src: str, source: dict, patch: list, verbatim: bool) -> dict:
    """The clean or verbatim transcript: the raw speech-recognition result is cached in
    work/<name>.raw.json for this source file and these settings; the hand fixes in
    work/transcript.patch.json are applied on every run and the result is written to work/<name>.json,
    which is what everything else (fillers.json word indices, tools/) refers to."""
    name = "transcript_verbatim" if verbatim else "transcript"
    label = "verbatim transcript" if verbatim else "transcript"
    raw_path, path = os.path.join(work, name + ".raw.json"), os.path.join(work, name + ".json")
    if not os.path.exists(raw_path) and os.path.exists(path):
        raw_path = path  # made by a version without patches: the file itself is the cache (hand edits kept)
    tr = read_json(raw_path) if os.path.exists(raw_path) and not a.redo_asr else None
    if tr and (tr.get("model_arg") != a.whisper_model or tr.get("lang_arg") != a.lang
               or (not verbatim and ("prompt" not in tr or tr.get("hint")))):
        tr = None  # settings changed, or cached by a version without the per-window prompt
    if tr and (file_changed(tr["source"], src) if tr.get("source")
               else abs(float(tr.get("duration", -1)) - len(audio) / asr.SR) > 0.01):
        log(f"{label}: the cache was made from a different file with this name; transcribing again")
        tr = None
    if tr:
        log(f"{label}: reusing cache ({len(tr['words'])} words, language={tr['language']})")
    else:
        t0 = time.time()
        tr = asr.transcribe(audio, model_name=a.whisper_model, language=None if a.lang == "auto" else a.lang,
                            verbatim=verbatim)
        tr["model_arg"], tr["lang_arg"] = a.whisper_model, a.lang
        tr["seconds"] = round(time.time() - t0, 1)
    if "gaps" not in tr:  # fresh, or cached by a version without the check
        _refill_gaps(asr, audio, vad, tr, a, label)
    tr["source"] = source
    raw_path = os.path.join(work, name + ".raw.json")
    write_json(raw_path, tr)
    if patch:
        words, n, missed = apply_patch(tr["words"], patch, "verbatim" if verbatim else "transcript")
        tr = {**tr, "words": words, "patch": {"applied": n, "missed": missed}}
        log(f"{label}: applied {n} hand fixes from transcript.patch.json"
            + (f"; WARNING: {len(missed)} found no word to change: "
               + ", ".join(f"{m.get('word', '')}@{m.get('at', '?')}" for m in missed) if missed else ""))
    write_json(path, tr)
    return tr


def _refill_gaps(asr, audio, vad, tr: dict, a, label: str) -> None:
    """B6: a whole-file pass can drop whole sentences. Find stretches where the speech detector heard
    speech for 3 s or more and the transcript has no word, and transcribe each on its own."""
    gaps = asr.word_gaps(vad, tr["words"])
    tr["gaps"] = {"found": gaps, "words_added": 0, "left": []}
    if not gaps:
        return
    secs = sum(b - x for x, b in gaps)
    log(f"WARNING: {label}: {len(gaps)} stretch(es) of speech with no words ({secs:.0f}s): "
        + ", ".join(f"{fmt_dur(x)}-{fmt_dur(b)}" for x, b in gaps) + "; transcribing them on their own")
    n = asr.fill_gaps(audio, tr, gaps, a.whisper_model, None if a.lang == "auto" else a.lang)
    left = asr.word_gaps(vad, tr["words"])
    tr["gaps"] = {"found": gaps, "words_added": n, "left": left}
    log(f"{label}: {n} words added" + (f"; still no words at " + ", ".join(
        f"{fmt_dur(x)}-{fmt_dur(b)}" for x, b in left) + " (music or noise? listen there)" if left else ""))


def _loudness_target(value: str, preset: Optional[str]) -> Optional[float]:
    """--loudness: a number in LUFS, 'off', or 'auto' (-14 for short videos, where feeds play everything
    near -14 and a quiet phone recording sounds weak; long-form keeps its own level)."""
    v = (value or "auto").strip().lower()
    if v == "off":
        return None
    if v == "auto":
        return -14.0 if preset == "shorts" else None
    try:
        return float(v)
    except ValueError:
        die(f"--loudness: expected a number in LUFS, 'off' or 'auto', got {value!r}")


def _patch_lines(t: dict) -> list:
    out = []
    for label, p in (("transcript", t.get("patch")), ("verbatim transcript", t.get("verbatim_patch"))):
        if p:
            s = f"- Hand fixes (work/transcript.patch.json) applied to the {label}: {p['applied']}"
            if p["missed"]:
                s += f"; **{len(p['missed'])} found no word**: " + ", ".join(
                    f"\"{m.get('word', '')}\" at {m.get('at', '?')}s" for m in p["missed"]) + " (fix their times)"
            out.append(s)
    return out


def _gap_lines(g) -> list:
    if not g or not g.get("found"):
        return []
    secs = sum(b - x for x, b in g["found"])
    s = (f"- Speech the whole-file transcript missed: {len(g['found'])} stretch(es), {secs:.0f}s; "
         f"{g['words_added']} words added by transcribing them on their own")
    if g.get("left"):
        s += "; still no words at " + ", ".join(f"{fmt_dur(x)}-{fmt_dur(b)}" for x, b in g["left"]) + " (listen there)"
    return [s]


def _loudness_line(v: dict) -> str:
    ld, n = v["loudness"], v.get("loudnorm")
    fmt = lambda x: "?" if x is None else f"{x:.1f}"  # noqa: E731
    s = f"- Loudness: {fmt(ld.get('lufs'))} LUFS, true peak {fmt(ld.get('true_peak'))} dBTP"
    if n:
        s += f" (normalised from {n['before']:.1f} to {n['target']:.0f} LUFS, {n['mode']}"
        s += ("; the peaks left no room for one gain, so loudnorm compressed it: listen for pumping)"
              if n["mode"] == "dynamic" else ")")
    elif ld.get("lufs") is not None and ld["lufs"] < QUIET_LUFS:
        s += " — quiet for a feed; rerun with --loudness -14"
    return s


def _write_report_md(path: str, r: dict) -> None:
    c, m = r.get("cuts", {}), r.get("media", {})
    lines = [f"# Edit report — {os.path.basename(r['input'])}", "",
             f"- Source: `{r['input']}` ({fmt_dur(m.get('duration', 0))}, {m.get('width')}x{m.get('height')}"
             f"{', stored rotated ' + str(m['rotation']) + '°' if m.get('rotation') else ''}"
             f"{', HDR ' + HDR_TRANSFERS[m['color_transfer']] if m.get('color_transfer') in HDR_TRANSFERS else ''})",
             f"- Edited length: {fmt_dur(c.get('edited_duration', 0) / r.get('speed', 1.0))}"
             f"{' at ' + str(r['speed']) + 'x speed' if r.get('speed') else ''} — removed {c.get('num_cuts')} pauses/fillers, "
             f"{c.get('removed_seconds')}s ({c.get('removed_percent')}%), longest {c.get('longest_cut')}s",
             f"- Pause preset: no cuts (--no-cut)" if c.get('preset') == "no cuts" else
             f"- Pause preset: {c.get('preset')} — max_pause={c.get('settings', {}).get('max_pause')}s, "
             f"keep_pause={c.get('settings', {}).get('keep_pause')}s",
             f"- Transcript: language={r.get('transcript', {}).get('language')}, "
             f"model={r.get('transcript', {}).get('model')}, words={r.get('transcript', {}).get('words')}",
             *_gap_lines(r.get("transcript", {}).get("gaps")),
             *_patch_lines(r.get("transcript", {})),
             f"- Subtitles: {r.get('subtitles', {}).get('lines')} lines "
             f"(zh {r.get('subtitles', {}).get('zh')}, en {r.get('subtitles', {}).get('en')})"]
    e = c.get("edges")
    if e:
        lines.append(f"- Cut edges in audible sound: {e['edges_in_sound']} (before moving them to quiet points: "
                     f"{e['edges_in_sound_before']}); {e['moved']} cuts moved, {e['split']} split around a sound, "
                     f"{e['dropped']} dropped (pause kept or glued filler left in)")
    h = r.get("hook")
    if h:
        lines.append(f"- Cold open: {', '.join(f'{x:.2f}-{y:.2f}s' for x, y in h['spans'])} plays first "
                     f"({h['seconds']}s, {'moved' if h['mode'] == 'move' else 'teaser: also kept in place'})")
    for x in r.get("inserts", []):
        lines.append(f"- Inserted clip `{os.path.basename(x['clip'])}` at {fmt_dur(x.get('edit_time', 0))} in the edit "
                     f"({x.get('edit_seconds')}s, loudness {x['gain_db']:+.1f} dB)")
    fz = r.get("fillers")
    if fz:
        lines.append(f"- Filler words: cut {sum(fz['cut'].values())} of {fz['candidates']} candidates "
                     f"{fz['cut']}, {fz['seconds']}s ({'reviewed' if fz['reviewed'] else 'automatic only'}; "
                     f"see fillers_review.md)")
    if fz and fz.get("content_suggested"):
        lines.append(f"- Content cuts: {fz['content_suggested']} suggested, {fz['content_cut']} approved "
                     f"(see fillers_review.md)")
    for m in r.get("animations", []):
        lines.append(f"- Animation {fmt_dur(m['start'])}-{fmt_dur(m['end'])}: `{os.path.basename(m['file'])}`")
    for m in r.get("broll", []):
        lines.append(f"- B-roll insert point at {fmt_dur(m['edit_time'])} in the edit: \"{m['text']}\"")
    t = r.get("translation")
    if t:
        lines.append(f"- Translation: {json.dumps(t, ensure_ascii=False)}")
    k = r.get("kdenlive")
    if k:
        lines += ["", "## Kdenlive project", f"- File: `{k['file']}` (open it in Kdenlive; subtitles in "
                  f"`{os.path.basename(k['file'])}.ass`)",
                  f"- Check: {'OK' if k['check']['ok'] else k['check']['problems']}",
                  f"- Tracks: " + ", ".join(f"{t['type']}:{t['name']} ({t['segments']})" for t in k["check"]["tracks"])]
    d = r.get("draft")
    if d:
        lines += ["", "## Jianying draft", f"- Name: **{d['name']}**",
                  f"- Installed at: `{d.get('installed', 'not installed')}`",
                  f"- Check: {'OK' if d['check']['ok'] else d['check']['problems']}",
                  f"- Tracks: " + ", ".join(f"{t['type']}:{t['name']} ({t['segments']})" for t in d["check"]["tracks"])]
    v = r.get("render")
    if v:
        ck = v["check"]
        lines += ["", "## Exported MP4", f"- File: `{v['file']}`",
                  f"- Encoder: {v['encoder']}, burned subtitles: {v['burned_subtitles']}, {v['seconds']}s",
                  *([f"- Colour: {v['hdr_to_sdr']} (HDR) source tone-mapped to BT.709 SDR"] if v.get("hdr_to_sdr") else []),
                  *([_loudness_line(v)] if v.get("loudness") else []),
                  f"- Duration {ck['duration_s']}s (expected {ck['expected_s']}s)",
                  f"- A/V sync probes (offset vs expected audio): " +
                  ", ".join(f"{p['t']}s: {p['offset_ms']:+.0f}ms (r={p['corr']})" for p in ck["sync_probes"]),
                  f"- Check: {'OK' if ck['ok'] else ck['problems']}"]
    lines += ["", f"Total time: {fmt_dur(r.get('total_seconds', 0))}", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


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
        print("Kdenlive: not installed (brew install --cask kdenlive); --editor auto falls back to Jianying")
    from .draft import find_drafts_root
    try:
        print(f"Jianying drafts folder: {find_drafts_root(a.drafts_root)}")
    except FileNotFoundError as e:
        print(f"Jianying drafts folder: {e}")
    free = shutil.disk_usage(os.path.expanduser("~")).free / 1024 ** 3
    print(f"free disk: {free:.0f} GB")
    print(f"translation model for this machine: {_pick_mt_model('auto')}")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jianjian", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("edit", help="edit a podcast recording")
    e.add_argument("input")
    e.add_argument("--out", help="output folder (default: <video folder>/<name>_edit)")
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
    s.add_argument("--max-chars", type=float, default=20.0, help="max Chinese characters per subtitle line")
    s.add_argument("--redo-asr", action="store_true", help="ignore cached VAD/transcript")
    j = e.add_argument_group("editor project (Kdenlive or Jianying)")
    j.add_argument("--editor", choices=["auto", "kdenlive", "jianying"], default="auto",
                   help="auto (default): a Kdenlive project, or a Jianying draft if only Jianying is installed")
    j.add_argument("--draft-name", help="name of the Kdenlive project / Jianying draft")
    j.add_argument("--drafts-root", default="", help="Jianying drafts folder")
    j.add_argument("--no-draft", action="store_true", help="no editor project, only the MP4")
    j.add_argument("--no-install", action="store_true", help="build the draft but don't copy it into Jianying")
    j.add_argument("--path-map", action="append", default=[], help=argparse.SUPPRESS)
    r = e.add_argument_group("export")
    r.add_argument("--no-render", action="store_true")
    r.add_argument("--no-burn", dest="burn", action="store_false", help="don't burn subtitles into the MP4")
    r.add_argument("--soft-subs", action="store_true", help="also embed selectable subtitle tracks")
    r.add_argument("--encoder", default="auto", help="auto | h264_videotoolbox | libx264")
    r.add_argument("--fps", type=int, default=30, choices=[24, 25, 30, 48, 50, 60])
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
    c.add_argument("--fps", type=int, default=30)
    c.set_defaults(func=cmd_clips)

    d = sub.add_parser("doctor", help="check the environment")
    d.add_argument("--drafts-root", default="")
    d.set_defaults(func=cmd_doctor)

    rr = sub.add_parser("rerun", help="run an edit again with the arguments it used (from its job.json)")
    rr.add_argument("job", help="the edit's output folder, or its job.json")
    rr.set_defaults(func=cmd_rerun)

    a = p.parse_args(argv)
    a.argv = list(sys.argv[1:] if argv is None else argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
