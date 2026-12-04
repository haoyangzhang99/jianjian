"""Media probing (PyAV, with an ffprobe fallback)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, asdict

HDR_TRANSFERS = {"arib-std-b67": "HLG", "smpte2084": "PQ"}


FPS_CHOICES = (24, 25, 30, 48, 50, 60)


def output_fps(fps: float) -> int:
    """The frame rate to edit at: the source's, rounded to a standard rate (29.97 -> 30, 59.94 -> 60);
    30 for anything else (a variable-rate screen recording, a 15-fps webcam)."""
    best = min(FPS_CHOICES, key=lambda c: abs(c - fps))
    return best if abs(best - fps) < 0.6 else 30


@dataclass
class MediaInfo:
    path: str
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool
    video_start: float = 0.0
    audio_start: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    # width/height above are as displayed: a phone video stored 3840x2160 with a 90° display matrix
    # is 2160x3840 here (FFmpeg's filters rotate the frames the same way). rotation is the matrix.
    rotation: int = 0
    color_transfer: str = ""  # e.g. bt709, arib-std-b67 (HLG), smpte2084 (PQ)

    @property
    def hdr(self) -> str:
        """'HLG' / 'PQ' for an HDR source, '' otherwise."""
        return HDR_TRANSFERS.get(self.color_transfer, "")

    def to_dict(self):
        return asdict(self)


def _probe_av(path: str) -> MediaInfo:
    import av
    with av.open(path) as c:
        v = next((s for s in c.streams if s.type == "video"), None)
        a = next((s for s in c.streams if s.type == "audio"), None)
        if v is None:
            raise ValueError("no video stream")
        dur = float(c.duration / 1_000_000) if c.duration else float(v.duration * v.time_base)
        rate = v.average_rate or v.guessed_rate or 30
        vs = float(v.start_time * v.time_base) if v.start_time is not None else 0.0
        as_ = float(a.start_time * a.time_base) if (a is not None and a.start_time is not None) else 0.0
        return MediaInfo(path, dur, v.codec_context.width, v.codec_context.height, float(rate),
                         a is not None, vs, as_, v.codec_context.name, a.codec_context.name if a else "")


def _probe_ffprobe(path: str) -> MediaInfo:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("neither PyAV nor ffprobe available")
    out = subprocess.run([exe, "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    return MediaInfo(path, float(d["format"]["duration"]), int(v["width"]), int(v["height"]), fps,
                     a is not None, float(v.get("start_time", 0) or 0), float((a or {}).get("start_time", 0) or 0),
                     v.get("codec_name", ""), (a or {}).get("codec_name", ""))


# HLG / PQ → BT.709 SDR. hable keeps skin tones; mobius blew out highlights and an unmapped HLG source
# looks grey and green once it is 8-bit SDR. Mapped from the decoded 10-bit frames (needs zscale).
SDR_TAGS = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def sdr_filter(info: "MediaInfo") -> str:
    """Filter chain mapping an HDR source to BT.709 SDR (ends in yuv420p); '' for an SDR source."""
    if not info.hdr:
        return ""
    return (f"zscale=tin={info.color_transfer}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,"
            "format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def stream_details(path: str) -> dict:
    """Display rotation and colour transfer of the first video stream, read from `ffmpeg -i`.
    Neither PyAV nor the ffprobe fields above report the display matrix, and every ffmpeg prints it."""
    from .util import find_ffmpeg
    exe = find_ffmpeg()
    if not exe:
        return {"rotation": 0, "color_transfer": ""}
    err = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    rot = re.search(r"displaymatrix: rotation of (-?[\d.]+) degrees", err)
    line = next((l for l in err.splitlines() if re.search(r"Stream #\d+:\d+.*: Video:", l)), "")
    trc = next((t for t in ("arib-std-b67", "smpte2084", "bt709") if t in line), "")
    return {"rotation": int(round(float(rot.group(1)))) % 360 if rot else 0, "color_transfer": trc}


def probe(path: str) -> MediaInfo:
    try:
        info = _probe_av(path)
    except ImportError:
        info = _probe_ffprobe(path)
    d = stream_details(path)
    info.rotation, info.color_transfer = d["rotation"], d["color_transfer"]
    if info.rotation in (90, 270):
        info.width, info.height = info.height, info.width
    return info
