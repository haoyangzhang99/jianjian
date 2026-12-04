"""`jianjian edit`, as a job run in stages.

Each stage reads and fills fields of one EditJob, so a later stage (or a later run) can tell what
an earlier one found: probe → transcribe → fillers → cut → subtitles → overlays → project → render
→ finish. `EditJob(args).run()` runs them all; the arguments are the parsed `jianjian edit` options.
"""
from __future__ import annotations

import os
import time
from typing import List, Optional, Tuple

from . import __version__
from .cuts import (PRESETS, CutSettings, TimeMap, apply_hooks, apply_inserts, keep_ranges_from_cuts, plan,
                   preset_table, stats)
from .cuts import PRESET_ALIASES
from .job import JOB_VERSION, apply_patch, edit_inputs, fingerprint, unique_path
from .job import changed as file_changed
from .report import write_report_md
from .subs import Cue, CueSettings, build_cues, remap, write_ass, write_srt
from .util import die, find_ffmpeg, ffmpeg_caps, fmt_dur, is_mac, log, mac_ram_gb, read_json, set_log_file, write_json


def default_font() -> str:
    return "PingFang SC" if is_mac() else "Noto Sans CJK SC"


def parse_glossary(path: str) -> dict:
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


def pick_mt_model(arg: str) -> str:
    from .translate import DEFAULT_MODELS
    if arg and arg != "auto":
        return DEFAULT_MODELS.get(arg, arg)
    ram = mac_ram_gb() or 8
    return DEFAULT_MODELS["large" if ram >= 15.5 else "small"]


def loudness_target(value: str, preset: Optional[str]) -> Optional[float]:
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


def load_transcript(asr, audio, vad, a, work: str, src: str, source: dict, patch: list, verbatim: bool) -> dict:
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
        refill_gaps(asr, audio, vad, tr, a, label)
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


def refill_gaps(asr, audio, vad, tr: dict, a, label: str) -> None:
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
    log(f"{label}: {n} words added" + ("; still no words at " + ", ".join(
        f"{fmt_dur(x)}-{fmt_dur(b)}" for x, b in left) + " (music or noise? listen there)" if left else ""))


class EditJob:
    """One `jianjian edit` run. Fields are filled stage by stage; see the module docstring."""

    def __init__(self, a):
        self.a = a
        self.t_start = time.time()
        # filled by the stages
        self.info = None            # MediaInfo of the source
        self.audio = None           # 16-kHz mono samples of the source
        self.vad: List[Tuple[float, float]] = []
        self.source: dict = {}      # fingerprint of the source file
        self.patch: list = []       # work/transcript.patch.json
        self.tr: dict = {}          # the clean transcript
        self.vw: Optional[list] = None   # verbatim words (with --cut-fillers)
        self.cands: Optional[list] = None  # filler / content candidates
        self.fill_spans: list = []
        self.content_spans: list = []  # the approved content cuts among fill_spans
        self.loud = None            # edges.Loudness of the source (when pauses are cut)
        self.protect: list = []     # words no cut may reach into
        self.cs: Optional[CutSettings] = None
        self.preset = ""
        self.cuts: list = []
        self.keeps: list = []
        self.edges: Optional[dict] = None
        self.insert_media: list = []  # (path, MediaInfo) of the converted clips that media 1, 2, ... refer to
        self.tmap: Optional[TimeMap] = None
        self.cues: List[Cue] = []
        self.tl_cues: List[Cue] = []
        self.tracks: tuple = ()
        self.order: tuple = ()
        self.zh_cues: list = []
        self.ass_path = ""
        self.cards: list = []
        self.anims: list = []       # (rendered clip, MediaInfo, first frame, end frame) on the final timeline
        self.holds: list = []       # per animation: runs to the end of the video, so the MP4 holds its last frame

    # --- set-up ---------------------------------------------------------------------------------

    def start(self) -> None:
        a = self.a
        self.src = os.path.abspath(os.path.expanduser(a.input))
        if not os.path.isfile(self.src):
            die(f"input not found: {self.src}")
        self.stem = os.path.splitext(os.path.basename(self.src))[0]
        self.out = os.path.abspath(os.path.expanduser(
            a.out or os.path.join(os.path.dirname(self.src), f"{self.stem}_edit")))
        self.brief = self._load_brief()
        if not 0.5 <= a.speed <= 2.0:
            die("--speed must be between 0.5 and 2.0")
        if not (a.preset or a.no_cut or (a.max_pause and a.keep_pause)):
            die("choose how tightly to cut pauses — there is no default, the right pace depends on the "
                "video:\n" + preset_table() + "\nUse --preset NAME, or --max-pause S --keep-pause S, or --no-cut.")
        a.preset = PRESET_ALIASES.get(a.preset, a.preset)
        self.work = os.path.join(self.out, "work")
        os.makedirs(self.work, exist_ok=True)
        set_log_file(os.path.join(self.work, "run.log"))
        log(f"jianjian {__version__} — job for {self.src}")
        log(f"output folder: {self.out}")
        if self.brief:
            log(self._brief_note)
        self.report = {"input": self.src, "output_dir": self.out, "version": __version__, "stages": {}}
        if self.brief:
            self.report["brief"] = {"file": self.brief["_path"], "recipe": self.brief["recipe"],
                                    "checkpoints": self.brief["checkpoints"]}
        self.job = {"job_version": JOB_VERSION, "jianjian": __version__, "cmd": "edit", "cwd": os.getcwd(),
                    "argv": getattr(a, "argv", None), "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "inputs": [fingerprint(p) for p in edit_inputs(a) if os.path.isfile(p)]}
        write_json(os.path.join(self.out, "job.json"), self.job)

    def _load_brief(self) -> Optional[dict]:
        """The confirmed brief (--brief, or brief.json in the output folder). Without one, `edit` needs
        explicit settings (--preset ...): guessing them is what the brief's questions are for."""
        from .brief import apply_to_args
        a = self.a
        explicit = a.preset or a.no_cut or (a.max_pause and a.keep_pause)
        path = a.brief or os.path.join(self.out, "brief.json")
        path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(path):
            if a.brief:
                die(f"--brief: not found: {path}")
            if not explicit:
                die("no brief for this video yet. Run `jianjian intake VIDEO` and ask the user its questions, then "
                    "`jianjian brief VIDEO --answers answers.json` and show them the confirmation sheet; or give the "
                    "settings yourself:\n" + preset_table() + "\nUse --preset NAME, or --max-pause S --keep-pause S, "
                    "or --no-cut.")
            return None
        if not a.brief and explicit:
            return None  # explicit settings and no --brief: the flags alone decide
        b = read_json(path)
        if not b.get("confirmed"):
            die(f"{path} isn't confirmed yet: show the user its confirmation sheet, and after their OK run "
                f"`jianjian brief --confirm {path}`")
        apply_to_args(b, a)
        b["_path"] = path
        print_settings = ", ".join(f"{k}={v}" for k, v in b["settings"].items())
        self._brief_note = f"brief: {b['recipe']} ({print_settings}), confirmed {b['confirmed']}"
        return b

    def path(self, name: str) -> str:
        return os.path.join(self.out, name)

    # --- stages ---------------------------------------------------------------------------------

    def probe(self) -> None:
        from .media import probe
        info = self.info = probe(self.src)
        if self.a.fps is None:
            from .media import output_fps
            self.a.fps = output_fps(info.fps)
            log(f"frame rate: {self.a.fps} fps (the source's; --fps to change)")
        write_json(os.path.join(self.work, "media.json"), info.to_dict())
        log(f"media: {fmt_dur(info.duration)}, {info.width}x{info.height} @ {info.fps:.2f} fps, "
            f"audio={'yes' if info.has_audio else 'NO'}"
            + (f", stored rotated {info.rotation}° (frames are turned upright)" if info.rotation else "")
            + (f", {info.hdr} HDR (mapped to SDR in the MP4)" if info.hdr else ""))
        if not info.has_audio:
            die("input has no audio stream")
        if abs(info.video_start - info.audio_start) > 0.05:
            log(f"WARNING: video/audio stream start offset {info.video_start - info.audio_start:+.3f}s in source")
        self.report["media"] = info.to_dict()

    def transcribe(self) -> None:
        """Audio, speech detection and the clean transcript, cached in work/ for this source file."""
        from . import asr
        a, src, work = self.a, self.src, self.work
        self.audio = asr.load_audio(src)
        self.source = fingerprint(src)
        vad_path = os.path.join(work, "vad.json")
        cached = read_json(vad_path) if os.path.exists(vad_path) and not a.redo_asr else None
        if (isinstance(cached, dict) and not file_changed(cached.get("source"), src)
                and cached.get("threshold") == a.vad_threshold):
            self.vad = [tuple(x) for x in cached["regions"]]
            log(f"VAD: reusing {len(self.vad)} regions from cache")
        else:  # none yet, another source file, or a cache from before source checks (a bare list): cheap to redo
            if isinstance(cached, dict) and file_changed(cached.get("source"), src):
                log("source file changed since the cached analysis (size or date): analysing it again")
            self.vad = asr.run_vad(self.audio, threshold=a.vad_threshold)
            write_json(vad_path, {"source": self.source, "threshold": a.vad_threshold, "regions": self.vad})
        patch_path = os.path.join(work, "transcript.patch.json")
        self.patch = read_json(patch_path) if os.path.exists(patch_path) else []
        tr = self.tr = load_transcript(asr, self.audio, self.vad, a, work, src, self.source, self.patch, verbatim=False)
        self.report["transcript"] = {"language": tr["language"], "model": tr["model"], "words": len(tr["words"]),
                                     "seconds": tr.get("seconds"), "gaps": tr["gaps"], "patch": tr.get("patch")}
        self.protect = list(tr["words"])

    def fillers(self) -> None:
        """Optional: a second, verbatim transcript keeps "uh/um" with timestamps; candidates to cut."""
        a = self.a
        if not (a.cut_fillers or a.fillers) or a.no_cut:
            return
        from . import asr
        from . import fillers as fl
        vt = load_transcript(asr, self.audio, self.vad, a, self.work, self.src, self.source, self.patch,
                             verbatim=True)
        self.report["transcript"]["verbatim_patch"] = vt.get("patch")
        vw = self.vw = vt["words"]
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
        self.cands = cands
        write_json(self.path("fillers.json"), fl.describe(cands, vw))
        fl.write_review_md(self.path("fillers_review.md"), cands, vw)
        self.fill_spans = fl.spans(cands, vw, a.fps, audio=self.audio)
        self.content_spans = fl.spans([c for c in cands if c["kind"] == "content" and c["cut"]], vw, a.fps)
        gone = fl.cut_word_indices(cands)
        self.protect += [w for i, w in enumerate(vw) if i not in gone]
        kinds = {}
        for c in cands:
            if c["cut"]:
                kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        fsec = sum(b - a_ for a_, b in self.fill_spans)
        log(f"fillers: cutting {sum(kinds.values())} of {len(cands)} candidates {kinds}, {fsec:.1f}s; "
            f"review list: fillers_review.md")
        content = [c for c in fl.describe(cands, vw) if c["kind"] == "content"]
        if content:
            log(f"content: {len(content)} cut suggestions for review ({sum(c['end'] - c['start'] for c in content):.0f}s; "
                f"{sum(1 for c in content if c['cut'])} approved), see fillers_review.md")
        self.report["fillers"] = {"candidates": len(cands), "cut": kinds, "seconds": round(fsec, 1),
                                  "reviewed": bool(a.fillers),
                                  "content_suggested": len(content), "content_cut": sum(1 for c in content if c["cut"])}

    def cut(self) -> None:
        """The cut plan: pauses and fillers out, edges in quiet, then the cold open and inserted clips."""
        a, info, report = self.a, self.info, self.report
        mp, kp, _ = PRESETS.get(a.preset, (None, None, ""))
        cs = self.cs = CutSettings(max_pause=a.max_pause or mp or 0.9, keep_pause=a.keep_pause or kp or 0.45, fps=a.fps)
        self.preset = "no cuts" if a.no_cut else a.preset or "custom"
        if a.no_cut:
            log("pause preset: no cuts (--no-cut: full length, subtitles only)")
            keeps = keep_ranges_from_cuts([], info.duration, a.fps)
            cuts = []
        else:
            log(f"pause preset: {self.preset} (pauses > {cs.max_pause}s -> {cs.keep_pause}s)")
            _speech, cuts, keeps = plan(self.vad, self.protect, info.duration, cs, self.fill_spans)
            # keep every cut out of audible sound: edges move to quiet points (see edges.py)
            from .edges import Loudness, edges_in_sound, refine_cuts
            loud = self.loud = Loudness(self.audio)
            before = edges_in_sound(cuts, loud)
            cuts, est = refine_cuts(cuts, self.fill_spans, loud, a.fps)
            keeps = keep_ranges_from_cuts(cuts, info.duration, a.fps)
            est.update(edges_in_sound_before=before, edges_in_sound=edges_in_sound(cuts, loud))
            self.edges = est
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
                for w in self.tr["words"]:
                    for t, which in ((h0, "start"), (h1, "end")):
                        if float(w["s"]) + 0.02 < t < float(w["e"]) - 0.02:
                            log(f"NOTE: hook {which} {t:.2f}s falls inside the word {w['w'].strip()!r} "
                                f"({w['s']:.2f}-{w['e']:.2f}s); use word or cue times from original-timeline.srt")
        self.cuts, self.keeps = cuts, keeps
        if a.insert:
            self._inserts()
        keeps = self.keeps
        st = stats(keeps, info.duration, a.fps)
        write_json(self.path("cuts.json"), {
            "settings": cs.to_dict(), "stats": st,
            "keep_ranges": [[round(k.src_start, 4), round(k.src_end, 4), round(k.tl_start, 4)] + ([k.media] if k.media else [])
                            for k in keeps],
            "removed": [[round(x, 3), round(y, 3)] for x, y in cuts]})
        log(f"cuts: removed {st['num_cuts']} pauses/fillers, {st['removed_seconds']:.1f}s "
            f"({st['removed_percent']}%), {fmt_dur(st['source_duration'])} -> {fmt_dur(st['edited_duration'])}")
        report["cuts"] = {"preset": self.preset, "settings": cs.to_dict(), **st}
        if not a.no_cut:
            report["cuts"]["edges"] = self.edges
        self.tmap = TimeMap(keeps)
        # B-roll: places where a speaker asks for something to be shown ("put the clip here")
        from .content import broll_markers
        report["broll"] = [{**m, "edit_time": round(self.tmap.to_timeline(m["start"]) / a.speed, 2)}
                           for m in broll_markers(self.tr["words"], *([self.vw] if self.vw else []))]
        for m in report["broll"]:
            log(f"B-roll: insert point at {fmt_dur(m['edit_time'])} in the edit: {m['text'][:70]!r}")

    def _inserts(self) -> None:
        """Clips put into the edit (a film scene the speakers talk about): converted to fit, see inserts.py."""
        a, info, report, src = self.a, self.info, self.report, self.src
        from .inserts import loudness, prepare
        ff = find_ffmpeg()
        if not ff:
            die("--insert needs ffmpeg (run setup.sh)")
        lpath = os.path.join(self.work, "loudness.json")
        ld = read_json(lpath) if os.path.exists(lpath) else {}
        if ld.get("src") != src or ld.get("size") != os.path.getsize(src):
            lufs, peak = loudness(ff, src)
            ld = {"src": src, "size": os.path.getsize(src), "lufs": lufs, "peak": peak}
            write_json(lpath, ld)
        idir = self.path("inserts")
        os.makedirs(idir, exist_ok=True)
        enc = "libx264" if ffmpeg_caps(ff).get("libx264") else "h264_videotoolbox"
        report["inserts"], lengths = [], []
        for n, (at, clip) in enumerate(a.insert, 1):
            dest = os.path.join(idir, f"{n}_{os.path.splitext(os.path.basename(clip))[0]}.mp4")
            try:
                mi, done = prepare(ff, clip, dest, info.width, info.height, a.fps, a.speed, ld.get("lufs"), encoder=enc)
            except (ValueError, RuntimeError) as e:
                die(f"--insert: {e}")
            self.insert_media.append((dest, mi))
            lengths.append(min(done["frames"], int(mi.duration * a.fps + 1e-6)) / a.fps)
            report["inserts"].append({"at": at, "file": dest, **done})
        try:
            self.keeps = apply_inserts(self.keeps, [(at, n) for (at, _), n in zip(a.insert, lengths)], a.fps)
        except ValueError as e:
            die(f"--insert: {e}")
        for k in self.keeps:
            if k.media:
                r = report["inserts"][k.media - 1]
                r["edit_time"], r["edit_seconds"] = round(k.tl_start / a.speed, 2), round(k.dur / a.speed, 2)
                log(f"insert: {os.path.basename(r['clip'])} plays at {fmt_dur(r['edit_time'])} in the edit "
                    f"({r['edit_seconds']:.1f}s, {r['gain_db']:+.1f} dB)")

    def subtitles(self) -> None:
        """Cues (reusing earlier translations), translation, then the cues on the final timeline."""
        a, report = self.a, self.report
        cues_path = self.path("cues.json")
        if a.cues:
            cues = [Cue(**{k: v for k, v in d.items() if k in Cue.__dataclass_fields__}) for d in read_json(a.cues)]
            log(f"cues: loaded {len(cues)} edited cues from {a.cues}")
        else:
            if a.max_chars is None:
                from .subs import sub_style_max_chars
                a.max_chars = sub_style_max_chars(a.sub_style, self.info.height > self.info.width)
            cues = build_cues(self.tr["words"], CueSettings(max_units=a.max_chars))
        if self.cands:
            # subtitles say what the edit says: cut repeats / discourse words / restarts leave the text
            from .fillers import strip_from_cues
            changed, flag = strip_from_cues(cues, self.cands, self.vw)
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

        # translation
        tracks = self.tracks = {"bi": ("zh", "en"), "zh": ("zh",), "en": ("en",), "none": ()}[a.subs]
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
                report["translation"] = translate_cues(need, pick_mt_model(a.mt_model),
                                                       glossary=parse_glossary(a.glossary))
            except ImportError as e:
                log(f"WARNING: translation skipped, mlx-lm not available ({e})")
                report["translation"] = {"skipped": str(e)}
        elif need:
            log(f"translation: skipped ({len(need)} lines left untranslated; translator={a.translator})")
            report["translation"] = {"skipped": "translator=none", "untranslated": len(need)}
        write_json(cues_path, [c.to_dict() for c in cues])
        self.cues = cues

        # on the final timeline: edited, then sped up by --speed
        tl_cues = remap(cues, self.tmap)
        if a.speed != 1.0:
            for c in tl_cues:
                c.tl_start, c.tl_end = c.tl_start / a.speed, c.tl_end / a.speed
            log(f"speed: {a.speed}x (pitch kept) -> {fmt_dur(self.tmap.edited_duration / a.speed)}")
            report["speed"] = a.speed
            if a.speed > 1.15:
                log("NOTE: above ~1.15x speech starts to sound rushed")
        for k in self.keeps:  # keep subtitles off inserted clips (a line ending right at a clip showed on its first frame)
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
        stem = self.stem
        # Chinese-only subtitles of a talk in another language follow the translation's own sentences
        from .subs import reflow_translation, sub_style_max_chars
        width = a.max_chars or sub_style_max_chars(a.sub_style, self.info.height > self.info.width)
        self.zh_cues = reflow_translation(tl_cues, width) if any(c.lang != "zh" for c in tl_cues) else tl_cues
        write_srt(self.path(f"{stem}.zh.srt"), self.zh_cues, "zh")
        write_srt(self.path(f"{stem}.en.srt"), tl_cues, "en")
        first = ("en", "zh") if a.sub_order == "en" else ("zh", "en")
        write_srt(self.path(f"{stem}.bilingual.srt"), tl_cues, "bi", order=first)
        write_srt(self.path(f"{stem}.original-timeline.srt"), cues, "bi", timeline=False, order=first)
        self.tl_cues = tl_cues
        self.ass_path = self.path(f"{stem}.bilingual.ass")
        self.order = tuple(t for t in first if t in tracks)

    def review(self) -> None:
        """Where to listen first, and the checks that used to be done by ear (review.py)."""
        from . import review as rv
        a = self.a
        eaten = rv.eaten_words(self.tr["words"], self.cuts, self.fill_spans) if self.cuts else []
        left = rv.short_leftovers(self.keeps, self.content_spans)
        bare = rv.uncovered_speech(self.vad, self.tmap, a.speed, [(c.tl_start, c.tl_end) for c in self.tl_cues]) \
            if self.tracks else []
        pts = rv.listen_points(tmap=self.tmap, speed=a.speed, keeps=self.keeps, cuts=self.cuts,
                               content=self.content_spans, loud=self.loud,
                               hook_seconds=self.report.get("hook", {}).get("seconds"),
                               eaten=eaten, leftovers=left, uncovered=bare)
        self.report["review"] = {
            "listen": pts, "eaten_words": eaten,
            "short_leftovers": [{"t": round(k.tl_start / a.speed, 2), "seconds": round(k.dur, 2)} for k in left],
            "uncovered_speech": [list(x) for x in bare]}
        if eaten:
            log(f"CHECK: pause cuts took out {len(eaten)} transcript words: "
                + ", ".join(f"{w['word']!r} at {w['start']}s" for w in eaten[:5]))
        if left:
            log(f"CHECK: {len(left)} scraps under {rv.SHORT_LEFTOVER}s left next to content cuts")
        if bare:
            log(f"CHECK: {len(bare)} stretches of speech without subtitles, {sum(b - x for x, b in bare):.0f}s")
        log(f"listen first: {len(pts)} places (report.md)")

    def overlays(self) -> None:
        """Explainer cards and animations, then the .ass file that carries the subtitles and cards."""
        a, info = self.a, self.info
        if a.cards:
            from .cards import load_cards
            self.cards = load_cards(a.cards, self.tmap)
            for cd in self.cards:
                cd["tl_start"], cd["tl_end"] = cd["tl_start"] / a.speed, cd["tl_end"] / a.speed
            log(f"cards: {len(self.cards)} explainer cards from {a.cards}")
        if a.animations:
            from .animations import find_npx, load_animations, render_animation
            from .media import probe
            npx = find_npx()
            if not npx:
                die("--animations needs Node.js 22+ (npx) for HyperFrames: brew install node")
            try:
                placed = load_animations(a.animations, self.tmap, self.tr["words"], a.fps, a.speed)
            except (ValueError, FileNotFoundError) as e:
                die(f"--animations: {e}")
            for an in placed:
                try:
                    mov = render_animation(an, self.out, self.work, info.width, info.height, a.fps, npx)
                except (ValueError, RuntimeError) as e:
                    die(f"--animations: {e}")
                self.anims.append((mov, probe(mov), an["f0"], an["f1"]))
                self.holds.append(an["to_end"])
            log(f"animations: {len(self.anims)} from {a.animations}: " + ", ".join(
                f"{fmt_dur(f0 / a.fps)}-{fmt_dur(f1 / a.fps)}" for _m, _i, f0, f1 in self.anims))
            self.report["animations"] = [{"file": m, "start": round(f0 / a.fps, 3), "end": round(f1 / a.fps, 3)}
                                         for m, _i, f0, f1 in self.anims]
        write_ass(self.ass_path, self.zh_cues if self.order == ("zh",) else self.tl_cues, info.width, info.height, a.font or default_font(), order=self.order,
                  cards=self.cards, style=a.sub_style)
        self.report["subtitles"] = {"lines": len(self.tl_cues), "zh": sum(1 for c in self.tl_cues if c.zh),
                                    "en": sum(1 for c in self.tl_cues if c.en),
                                    "style": a.sub_style, "max_chars": a.max_chars}

    def project(self) -> None:
        """The editor project, only on request (--project kdenlive)."""
        a = self.a
        if a.no_draft:
            log("NOTE: --no-draft is no longer needed: jianjian makes only the MP4 unless you add --project kdenlive")
        if a.project != "kdenlive":
            return
        from . import kdenlive as kd
        from .validate import check_project
        if not kd.find_app():
            log("NOTE: Kdenlive isn't installed; writing the project anyway (brew install --cask kdenlive)")
        name = kd.free_name(self.out, a.project_name or f"{self.stem}_auto_{time.strftime('%m%d-%H%M')}")
        subs = bool(self.order or self.cards)
        project = kd.build_project(
            self.out, name, self.info, self.src, self.keeps, a.fps, ass_path=self.ass_path if subs else "",
            speed=a.speed, inserts=list(self.insert_media), animations=list(self.anims))
        chk = check_project(project, self.keeps, a.fps, speed=a.speed,
                            local_media=[self.src] + [p for p, _ in self.insert_media] + [m for m, *_ in self.anims],
                            animations=len(self.anims), subtitles=subs)
        self.report["kdenlive"] = {"name": name, "file": project, "check": chk}
        log(f"Kdenlive project check: {'OK' if chk['ok'] else 'PROBLEMS: ' + '; '.join(chk['problems'])}")

    def render(self) -> None:
        """The MP4, its loudness, and the automatic checks of it."""
        a = self.a
        if a.no_render:
            return
        from . import asr
        from .inserts import loudness as measure_loudness
        from .render import QUIET_LUFS, render
        from .validate import check_render
        ff = find_ffmpeg()
        if not ff:
            log("WARNING: no ffmpeg found; skipping MP4 render (run setup.sh or install ffmpeg)")
            return
        caps = ffmpeg_caps(ff)
        mp4 = unique_path(self.path(f"{self.stem}_edited.mp4"))  # never overwrite an earlier MP4
        srts = [(self.path(f"{self.stem}.{t}.srt"), t) for t in self.order] if a.soft_subs else []
        want_burn = a.burn and bool(self.order)
        if want_burn and not caps["libass"]:
            log("NOTE: this ffmpeg has no libass; adding subtitles as selectable tracks instead of burning in")
            srts = [(self.path(f"{self.stem}.{t}.srt"), t) for t in self.order]
        target_lufs = loudness_target(a.loudness, a.preset)
        r = render(self.src, mp4, self.keeps, self.info, caps, fps=a.fps, ass_path=self.ass_path if want_burn else None,
                   srt_tracks=srts, encoder=a.encoder, speed=a.speed, inserts=self.insert_media,
                   animations=[(m, f0 / a.fps, hold) for (m, _i, f0, _f1), hold in zip(self.anims, self.holds)],
                   loudness=target_lufs)
        r["loudness"] = dict(zip(("lufs", "true_peak"), measure_loudness(ff, mp4)))
        if r["loudness"]["lufs"] is not None and r["loudness"]["lufs"] < QUIET_LUFS and target_lufs is None:
            log(f"WARNING: the MP4 is quiet ({r['loudness']['lufs']:.1f} LUFS); for a feed, add --loudness -14")
        probes = [c.tl_start for c in self.tl_cues][:: max(1, len(self.tl_cues) // 8)][:8]
        probes += [k.tl_start / a.speed + 1.0 for k in self.keeps if k.media]  # inside each inserted clip
        vr = check_render(mp4, self.audio, self.keeps, a.fps, sorted(probes), speed=a.speed, ffmpeg=ff,
                          insert_audio=[asr.load_audio(p) for p, _ in self.insert_media],
                          size=(self.info.width, self.info.height))
        r["check"] = vr
        self.report["render"] = {"file": mp4, **r}
        log(f"render check: {'OK' if vr['ok'] else 'PROBLEMS: ' + '; '.join(vr['problems'])}; "
            f"sync probes: " + ", ".join(f"{p['offset_ms']:+.0f}ms" for p in vr["sync_probes"]))

    def finish(self) -> int:
        """job.json, report.json and report.md; exit code 2 if a check failed."""
        report = self.report
        report["total_seconds"] = round(time.time() - self.t_start, 1)
        self.job["outputs"] = {"mp4": report.get("render", {}).get("file"), "report": self.path("report.md")}
        write_json(self.path("job.json"), self.job)
        report["job"] = self.job
        write_json(self.path("report.json"), report)
        write_report_md(self.path("report.md"), report)
        log(f"done in {fmt_dur(report['total_seconds'])}. Report: {self.path('report.md')}")
        ok = report.get("kdenlive", {}).get("check", {}).get("ok", True) and \
            report.get("render", {}).get("check", {}).get("ok", True)
        return 0 if ok else 2

    STAGES = ("probe", "transcribe", "fillers", "cut", "subtitles", "review", "overlays", "project", "render")

    def run(self) -> int:
        self.start()
        for stage in self.STAGES:
            getattr(self, stage)()
        return self.finish()
