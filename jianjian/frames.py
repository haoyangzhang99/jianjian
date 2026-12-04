"""`jianjian frames`: stills at chosen moments, tiled into one image with their times.

For checking an edit (does the card show at 0:12? is the speaker cut off?) and for choosing a look
(three styles side by side) without opening an editor or writing ffmpeg commands by hand.

    jianjian frames VIDEO 0:12 1:03.5 2:40 [-o sheet.jpg] [--width 480] [--cols 3]
    jianjian frames VIDEO --count 9          # evenly spaced
"""
from __future__ import annotations

import os
import subprocess
from typing import List, Optional

from .media import probe, sdr_filter
from .util import find_ffmpeg

FONTS = ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/SFNSMono.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/TTF/DejaVuSansMono.ttf")


def label(t: float) -> str:
    m, s = divmod(max(t, 0.0), 60)
    return f"{int(m)}:{s:04.1f}"


def even_times(duration: float, count: int) -> List[float]:
    """`count` moments spread over the video, away from the very first and last frame."""
    step = duration / count
    return [round(step * (k + 0.5), 2) for k in range(count)]


def contact_sheet(video: str, times: List[float], out: str, width: int = 480, cols: Optional[int] = None) -> dict:
    info = probe(video)
    bad = [t for t in times if not 0 <= t < info.duration]
    if bad:
        raise ValueError(f"outside the video (0-{info.duration:.1f}s): " + ", ".join(f"{t:g}" for t in bad))
    cols = cols or min(len(times), 4)
    rows = -(-len(times) // cols)
    h = int(round(width * info.height / info.width / 2) * 2)
    font = next((f for f in FONTS if os.path.isfile(f)), None)
    tm = sdr_filter(info)
    cmd, fc = [find_ffmpeg(), "-v", "error", "-y"], []
    for i, t in enumerate(times):
        cmd += ["-ss", f"{t:.3f}", "-i", video]
        chain = [tm] if tm else []
        chain += [f"scale={width}:{h}", "format=yuv420p", "trim=end_frame=1"]
        if font:
            size = max(14, width // 16)
            chain.append(f"drawtext=fontfile='{font}':text='{label(t).replace(':', chr(92) + ':')}':x=10:y=10:"
                         f"fontsize={size}:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw={size // 4}")
        fc.append(f"[{i}:v]" + ",".join(chain) + f"[f{i}]")
    if len(times) == 1:
        fc.append("[f0]copy[out]")
    else:
        layout = "|".join(f"{(k % cols) * width}_{(k // cols) * h}" for k in range(len(times)))
        fc.append("".join(f"[f{i}]" for i in range(len(times))) +
                  f"xstack=inputs={len(times)}:layout={layout}:fill=black[out]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[out]", "-frames:v", "1", "-q:v", "3", out]
    subprocess.run(cmd, check=True)
    return {"file": out, "frames": len(times), "cols": cols, "rows": rows, "tile": [width, h]}
