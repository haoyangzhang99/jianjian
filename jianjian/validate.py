"""Automatic checks on the Kdenlive project and the rendered MP4."""
from __future__ import annotations

import os
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .cuts import KeepRange
from .media import probe

SR = 16000


def check_project(path: str, keeps: Sequence[KeepRange], fps: int, speed: float = 1.0,
                  local_media: Sequence[str] = (), animations: int = 0, subtitles: bool = False) -> dict:
    """Re-read a generated Kdenlive project: one picture and one sound clip per keep range, on the
    same frames as the draft and the MP4; local_media: the files it uses, as seen from here."""
    from .kdenlive import clip_frames, summarize_project
    s = summarize_project(path)
    problems: List[str] = []
    a1, v1, v2 = s["tracks"]
    expected, tl_f = [], 0
    for k in keeps:
        fa = int(round(k.src_start * fps))
        n = int(round(k.src_end * fps)) - fa
        if n > 0:
            expected.append(clip_frames(tl_f, n, fa, speed))
            tl_f += n
    total = int(round(tl_f / speed))
    if s["duration_frames"] != total:
        problems.append(f"project length {s['duration_frames']} frames != expected {total}")
    for tr in (v1, a1):
        got = [sp[:3] for sp in tr["spans"]]
        if len(got) != len(expected):
            problems.append(f"{tr['name']}: {len(got)} clips != {len(expected)} keep ranges")
        elif got != expected:
            i = next(i for i, (g, e) in enumerate(zip(got, expected)) if g != e)
            problems.append(f"{tr['name']} clip {i}: (position, length, in) {got[i]} != {expected[i]}")
    if v2["segments"] != animations:
        problems.append(f"expected {animations} animations on V2, found {v2['segments']}")
    if v2["end"] > total:
        problems.append("an animation runs past the end of the timeline")
    if subtitles and not (s["subtitles"] and os.path.exists(s["subtitles"][0])):
        problems.append("subtitle file missing")
    for p in local_media:
        if not os.path.exists(p):
            problems.append(f"media file missing: {p}")
    return {
        "ok": not problems,
        "problems": problems,
        "tracks": [{"type": "audio" if t is a1 else "video", "name": t["name"], "segments": t["segments"]}
                   for t in (a1, v1, v2)],
        "duration_s": round(s["duration_frames"] / fps, 3),
    }


def _expected_audio(src_audio: np.ndarray, keeps: Sequence[KeepRange],
                    insert_audio: Sequence[np.ndarray] = ()) -> np.ndarray:
    # One frame is 16000/fps samples (533.33 at 30 fps), so each part's length comes from the
    # rounded timeline positions; rounding every part on its own drifts by a few samples per cut.
    audios = [src_audio] + list(insert_audio)
    parts = []
    for k in keeps:
        a = int(round(k.src_start * SR))
        n = int(round(k.tl_end * SR)) - int(round(k.tl_start * SR))
        part = audios[k.media][a:a + n]
        if len(part) < n:  # a clip's audio a few ms short: the render pads it with silence
            part = np.concatenate([part, np.zeros(n - len(part), dtype=np.float32)])
        parts.append(part)
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def _best_lag(a: np.ndarray, b: np.ndarray, max_lag: int):
    """Lag (samples) that best aligns b to a, and the normalized correlation at that lag."""
    a = a - a.mean()
    coarse = _scan(a, b, range(-max_lag, max_lag + 1, 16))
    # refine to the exact sample: a few samples off already lowers the correlation a lot
    return _scan(a, b, range(coarse[0] - 16, coarse[0] + 17))


def _scan(a: np.ndarray, b: np.ndarray, lags):
    best = (0, -1.0)
    for lag in lags:
        if lag >= 0:
            x, y = a[lag:], b[:len(b) - lag] if lag else b
        else:
            x, y = a[:lag], b[-lag:]
        n = min(len(x), len(y))
        if n < SR:
            continue
        x, y = x[:n], y[:n] - y[:n].mean()
        den = float(np.linalg.norm(x) * np.linalg.norm(y)) or 1.0
        c = float(np.dot(x, y) / den)
        if c > best[1]:
            best = (lag, c)
    return best


def _tempo(audio: np.ndarray, speed: float, ffmpeg: str) -> np.ndarray:
    """The expected audio sped up with the same atempo filter the render uses."""
    import subprocess
    proc = subprocess.run([ffmpeg, "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
                           "-af", f"atempo={speed}", "-f", "f32le", "-ar", str(SR), "-ac", "1", "pipe:1"],
                          input=audio.astype(np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(proc.stdout, dtype=np.float32)


def _envelope_lag(ref: np.ndarray, out: np.ndarray, i: int, win: int, max_lag: int, hop: int = 160):
    """Lag (samples, 10-ms steps) and correlation of the log-energy envelopes around sample i."""
    def env(x):
        n = len(x) // hop
        return np.log10((x[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-8)
    a = env(ref[i:i + win])
    best = (0, -1.0)
    for lag in range(-max_lag // hop, max_lag // hop + 1):
        j = i + lag * hop
        if j < 0:
            continue
        b = env(out[j:j + win])
        if len(b) < len(a) or a.std() == 0 or b.std() == 0:
            continue
        c = float(np.corrcoef(a, b[:len(a)])[0, 1])
        if c > best[1]:
            best = (lag * hop, c)
    return best


def check_render(out_path: str, src_audio: np.ndarray, keeps: Sequence[KeepRange], fps: int,
                 probe_times: Sequence[float], speed: float = 1.0, ffmpeg: str = "",
                 insert_audio: Sequence[np.ndarray] = (), size: Optional[Tuple[int, int]] = None) -> dict:
    """insert_audio: 16-kHz mono audio of the converted clips that keep ranges with media 1, 2, ... play.
    size: the source's displayed (width, height); the output must match it with no rotation left on."""
    from faster_whisper import decode_audio
    problems: List[str] = []
    info = probe(out_path)
    if info.rotation:
        problems.append(f"output still carries a {info.rotation}° rotation tag: players would turn it again")
    if size and (info.width, info.height) != tuple(size):
        problems.append(f"output is {info.width}x{info.height}, source displays as {size[0]}x{size[1]}")
    expected = (keeps[-1].tl_end if keeps else 0.0) / speed
    if abs(info.duration - expected) > 0.15:
        problems.append(f"output duration {info.duration:.3f}s != expected {expected:.3f}s")
    out_audio = decode_audio(out_path, sampling_rate=SR)
    exp_audio = _expected_audio(src_audio, keeps, insert_audio)
    if speed != 1.0:
        exp_audio = _tempo(exp_audio, speed, ffmpeg)
    audio_len_diff = len(out_audio) / SR - len(exp_audio) / SR
    if abs(audio_len_diff) > 0.1:
        problems.append(f"audio length differs from expected by {audio_len_diff:+.3f}s")
    probes = []
    win = 4 * SR
    for t in probe_times:
        i = int(t * SR)
        a = exp_audio[i:i + win]
        b = out_audio[i:i + win]
        if len(a) < win or len(b) < win or float(np.abs(a).max()) < 1e-3:
            continue
        if speed == 1.0:
            lag, corr = _best_lag(a, b, max_lag=int(0.25 * SR))
            min_corr = 0.6
        else:
            # time-stretched audio: atempo picks its overlap chunks differently at 48 kHz (render) and
            # 16 kHz (reference), so compare loudness envelopes, not waveforms
            lag, corr = _envelope_lag(exp_audio, out_audio, i, win, max_lag=int(0.25 * SR))
            min_corr = 0.8
        probes.append({"t": round(t, 2), "offset_ms": round(1000 * lag / SR, 1), "corr": round(corr, 3)})
        if abs(lag) > 0.045 * SR:
            problems.append(f"audio offset {1000 * lag / SR:+.0f} ms at {t:.1f}s")
        if corr < min_corr:
            problems.append(f"low audio match ({corr:.2f}) at {t:.1f}s")
    return {
        "ok": not problems,
        "problems": problems,
        "duration_s": round(info.duration, 3),
        "expected_s": round(expected, 3),
        "width": info.width, "height": info.height, "fps": round(info.fps, 3),
        "sync_probes": probes,
    }
