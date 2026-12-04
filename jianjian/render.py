"""Render the same edit straight from the source with FFmpeg (no video editor needed).

Sync strategy: video is resampled to a constant `fps` and cut with `select`; the audio is cut in
Python (build_audio) at 48 kHz, where one video frame is exactly 48000/fps samples. Every
keep-range boundary lies on that shared grid, so both streams drop exactly the same spans and the
result cannot drift, no matter how many cuts a 60-minute episode has. Each cut gets a few-ms
fade so cuts inside speech (removed filler words) don't click.
"""
from __future__ import annotations

import os
import subprocess
import time
from typing import Optional, Sequence, Tuple

from .cuts import KeepRange, source_runs
from .media import SDR_TAGS, MediaInfo, sdr_filter
from .util import log

AUDIO_SR = 48000


def _select_expr(keeps: Sequence[KeepRange], fps: int) -> str:
    half = 0.5 / fps
    terms = [f"between(t+{half:.6f},{k.src_start:.6f},{k.src_end:.6f})" for k in keeps]
    return "+".join(terms) if terms else "0"


def build_audio(src: str, keeps: Sequence[KeepRange], out_wav: str, audio_start: float = 0.0,
                fade_ms: float = 15.0, inserts: Sequence[Tuple[str, float]] = ()) -> float:
    """Write the edited audio (keep ranges joined, short fade at every join) as 16-bit WAV.
    Streams the source, so memory stays small even for a 2-hour episode. Keep ranges may jump back
    in the source (a cold open) or come from an inserted clip (inserts: (path, audio_start) of
    media 1, 2, ...): each source-ordered run is streamed on its own. Returns seconds."""
    import wave

    import av

    sr = AUDIO_SR
    runs = source_runs(keeps)
    medias = [(src, audio_start)] + list(inserts)
    ch = 1
    for path, _ in medias:  # stereo if any clip is stereo (a mono recording plays on both sides)
        with av.open(path) as c:
            ch = max(ch, min(c.streams.audio[0].codec_context.channels or 1, 2))
    total, gi = 0, 0
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        for run in runs:
            ranges = [(int(round(k.src_start * sr)), int(round(k.src_end * sr))) for k in run]
            # no fade-in only at the very start of the source; no fade-out only at the very end
            fade_in = [gi + j > 0 or a > 0 for j, (a, _b) in enumerate(ranges)]
            fade_out = [gi + j < len(keeps) - 1 for j in range(len(ranges))]
            path, start = medias[run[0].media]
            total += _write_run(path, ranges, fade_in, fade_out, wf, ch, start, fade_ms)
            gi += len(run)
    return total / sr


def _write_run(src, ranges, fade_in, fade_out, wf, ch, audio_start, fade_ms) -> int:
    """Append one source-ordered run of ranges (48-kHz sample indices) to wf; returns samples."""
    import av
    import numpy as np

    sr = AUDIO_SR
    total = sum(b - a for a, b in ranges)
    fade = max(1, int(sr * fade_ms / 1000))
    with av.open(src) as c:
        st = c.streams.audio[0]
        res = av.AudioResampler(format="flt", layout="stereo" if ch == 2 else "mono", rate=sr)
        pos = int(round(max(audio_start, 0.0) * sr))  # source sample index of the next sample
        ri, written = 0, 0

        def emit(buf: "np.ndarray", start: int):
            nonlocal ri, written
            end = start + len(buf)
            while ri < len(ranges) and ranges[ri][1] <= start:
                ri += 1
            k = ri
            while k < len(ranges) and ranges[k][0] < end:
                a, b = ranges[k]
                x0, x1 = max(a, start), min(b, end)
                seg = buf[x0 - start:x1 - start].copy()
                idx = np.arange(x0, x1)
                gain = np.ones(len(idx), dtype=np.float32)
                if fade_in[k]:
                    gain = np.minimum(gain, (idx - a + 0.5) / fade)
                if fade_out[k]:
                    gain = np.minimum(gain, (b - idx - 0.5) / fade)
                seg *= np.clip(gain, 0.0, 1.0)[:, None]
                wf.writeframes((np.clip(seg, -1.0, 1.0) * 32767).astype("<i2").tobytes())
                written += len(seg)
                k += 1

        if pos > 0:  # audio stream starts after the video: that stretch is silence
            emit(np.zeros((pos, ch), dtype=np.float32), 0)
        last = ranges[-1][1]
        for packet in c.demux(st):
            for frame in packet.decode():
                for out in res.resample(frame):
                    arr = out.to_ndarray().reshape(-1, ch)
                    emit(arr, pos)
                    pos += len(arr)
            if pos >= last:  # the rest of the source isn't in this run
                break
        else:
            for out in res.resample(None):
                arr = out.to_ndarray().reshape(-1, ch)
                emit(arr, pos)
                pos += len(arr)
    if written < total:  # source audio ended early: pad so A/V lengths match exactly
        wf.writeframes(b"\x00" * 2 * ch * (total - written))
    return total


LOUDNESS_TP, LOUDNESS_LRA = -1.5, 11.0  # true-peak ceiling and loudness range for --loudness
QUIET_LUFS = -20.0  # an MP4 quieter than this sounds too soft next to other videos in a feed


def _loudnorm_json(stderr: str) -> dict:
    import json
    return json.loads(stderr[stderr.rindex("{"):stderr.rindex("}") + 1])


def normalize_wav(ffmpeg: str, wav: str, target: float) -> dict:
    """Two-pass EBU R128 loudnorm of the edited audio, in place. Linear (one gain for the whole file)
    when the true-peak ceiling allows it; otherwise ffmpeg falls back to dynamic mode, which works like
    a compressor; the result says which happened."""
    spec = f"loudnorm=I={target}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}"
    p1 = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", wav, "-af", spec + ":print_format=json",
                         "-f", "null", "-"], capture_output=True, text=True)
    m = _loudnorm_json(p1.stderr)
    tmp = wav + ".norm.wav"
    p2 = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-y", "-i", wav, "-af",
                         f"{spec}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                         f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true:print_format=json",
                         "-ar", str(AUDIO_SR), "-c:a", "pcm_s16le", tmp], capture_output=True, text=True)
    if p2.returncode != 0:
        raise RuntimeError(f"loudnorm failed:\n{p2.stderr[-2000:]}")
    r = _loudnorm_json(p2.stderr)
    os.replace(tmp, wav)
    return {"target": target, "before": float(m["input_i"]), "mode": r.get("normalization_type", "")}


def render(src: str, out_path: str, keeps: Sequence[KeepRange], info: MediaInfo, caps: dict,
           fps: int = 30, ass_path: Optional[str] = None, srt_tracks: Sequence[tuple] = (),
           video_bitrate: str = "8M", crf: int = 20, encoder: str = "auto",
           duration_limit: Optional[float] = None, speed: float = 1.0,
           inserts: Sequence[Tuple[str, MediaInfo]] = (),
           animations: Sequence[Tuple[str, float]] = (), loudness: Optional[float] = None) -> dict:
    """inserts: (path, MediaInfo) of the clips that keep ranges with media 1, 2, ... play.
    animations: (transparent clip, start in seconds on the final timeline[, hold]), overlaid under the
    subtitles; with hold its last frame stays up to the video's last frame (an animation that ends the video)."""
    if AUDIO_SR % fps:
        raise ValueError(f"fps {fps} must divide {AUDIO_SR} (use 24, 25, 30, 48, 50 or 60)")
    work = os.path.dirname(os.path.abspath(out_path))
    # ffmpeg runs in the MP4's folder and names the .ass relatively (no escaping of a full path in
    # the subtitles filter), so its filter script stays here too
    # One input per source-ordered run: a cold open (--hook) jumps back in the source, which a
    # single select can't do. Later runs are opened with a fast seek near their start (PTS put
    # back so the frame grid and select times stay in source time) and joined with concat.
    # An inserted clip is a run of its own, read from its converted file (inserts.py).
    runs = source_runs(keeps)
    paths = [src] + [p for p, _ in inserts]
    tonemap = sdr_filter(info)
    if tonemap and not caps.get("zscale"):
        log(f"WARNING: {info.hdr} (HDR) source but this ffmpeg has no zscale: colours will look washed out "
            "(set JIANJIAN_FFMPEG to an ffmpeg built with libzimg)")
        tonemap = ""
    elif tonemap:
        log(f"{info.hdr} (HDR) source: tone-mapping to BT.709 SDR")
    inputs, chains = [], []
    for i, run in enumerate(runs):
        seek = max(0.0, run[0].src_start - 2.0) if len(runs) > 1 else 0.0
        inputs += (["-ss", f"{seek:.3f}"] if seek > 0 else []) + ["-i", paths[run[0].media]]
        restore = f"setpts=PTS+{seek:.3f}/TB," if seek > 0 else ""
        tm = f"{tonemap}," if tonemap and run[0].media == 0 else ""
        chains.append(f"[{i}:v]{restore}{tm}fps={fps},select='{_select_expr(run, fps)}',setpts=N/({fps}*TB)")
    if len(runs) == 1:
        vchain = chains[0]
    else:
        vchain = "".join(f"{c}[r{i}];\n" for i, c in enumerate(chains))
        vchain += "".join(f"[r{i}]" for i in range(len(runs)))
        vchain += f"concat=n={len(runs)}:v=1:a=0,setpts=N/({fps}*TB)"
    wav_in = len(runs)
    if speed != 1.0:  # speed the whole edit up uniformly (subtitle times are already scaled)
        vchain += f",setpts=PTS/{speed},fps={fps}"
    first_anim = wav_in + 1 + len(srt_tracks)  # animation clips are the last inputs
    for i, (_p, start, *hold) in enumerate(animations):
        eof = "repeat" if hold and hold[0] else "pass"
        vchain += (f"[b{i}];\n[{first_anim + i}:v]setpts=PTS-STARTPTS+{start:.6f}/TB[o{i}];\n"
                   f"[b{i}][o{i}]overlay=eof_action={eof}:format=auto")
    burn = bool(ass_path) and caps.get("libass")
    if burn:
        vchain += f",subtitles=filename='{os.path.basename(ass_path)}'"
    vchain += ",format=yuv420p[v]"
    script = os.path.join(work, "_render_filter.txt")
    with open(script, "w", encoding="utf-8") as f:
        f.write(vchain + (f";\n[{wav_in}:a]atempo={speed}[a]" if speed != 1.0 else ""))
    wav = os.path.join(work, "_render_audio.wav")
    t0 = time.time()
    build_audio(src, keeps, wav, audio_start=info.audio_start, inserts=[(p, m.audio_start) for p, m in inserts])
    log(f"audio built in {time.time() - t0:.0f}s (fades at {len(keeps) - 1} cuts"
        f"{f', {len(runs)} source runs' if len(runs) > 1 else ''})")
    norm = None
    if loudness is not None:
        norm = normalize_wav(caps["path"], wav, loudness)
        log(f"loudness: {norm['before']:.1f} -> {loudness:.0f} LUFS ({norm['mode']}"
            f"{'; the peaks left no room for one gain, so loudnorm compressed it' if norm['mode'] == 'dynamic' else ''})")

    if encoder == "auto":
        encoder = "h264_videotoolbox" if caps.get("videotoolbox") else ("libx264" if caps.get("libx264") else "mpeg4")
    venc = ["-c:v", encoder]
    if encoder == "h264_videotoolbox":
        venc += ["-b:v", video_bitrate, "-maxrate", video_bitrate, "-bufsize", "16M", "-profile:v", "high"]
    elif encoder == "libx264":
        venc += ["-crf", str(crf), "-preset", "veryfast", "-profile:v", "high"]
    else:
        venc += ["-q:v", "3"]

    fc_flag = ["-/filter_complex", script] if caps.get("major", 0) >= 7 else ["-filter_complex_script", script]
    cmd = [caps["path"], "-hide_banner", "-loglevel", "error", "-stats", "-y"] + inputs + ["-i", wav]
    for p, _lang in srt_tracks:
        cmd += ["-i", p]
    for p, *_ in animations:
        cmd += ["-i", p]
    cmd += fc_flag + ["-map", "[v]", "-map", "[a]" if speed != 1.0 else f"{wav_in}:a"]
    for i, (_p, lang) in enumerate(srt_tracks):
        cmd += ["-map", f"{wav_in + 1 + i}:0", f"-metadata:s:s:{i}", f"language={'chi' if lang == 'zh' else 'eng'}"]
    cmd += venc + ["-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-ar", str(AUDIO_SR)]
    if tonemap:
        cmd += SDR_TAGS
    if srt_tracks:
        cmd += ["-c:s", "mov_text"]
    if duration_limit:
        cmd += ["-t", f"{duration_limit:.3f}"]
    cmd += ["-movflags", "+faststart", out_path]

    log(f"rendering with {encoder}{' + burned-in subtitles' if burn else ''} ...")
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
    try:
        os.remove(wav)
    except OSError:
        pass
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-3000:]
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}):\n{tail}")
    el = time.time() - t0
    log(f"render done in {el:.0f}s -> {out_path}")
    return {"encoder": encoder, "burned_subtitles": burn, "seconds": round(el, 1), "fps": fps,
            "hdr_to_sdr": info.hdr if tonemap else "", "loudnorm": norm,
            "cmd": " ".join(cmd)}
