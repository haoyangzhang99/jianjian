"""What a run used and what it must not clobber.

- The cached analysis in work/ (VAD, transcripts) belongs to one source file: it records the file's
  size and modification time, and a different file with the same name is analysed again.
- Hand fixes to a transcript live in work/transcript.patch.json and are applied after every
  transcription, so --redo-asr no longer loses them.
- Each run writes job.json (its arguments and input files) and never overwrites an MP4;
  `jianjian rerun` repeats a run from its job.json.
"""
from __future__ import annotations

import os
import re
from typing import List, Optional, Sequence, Tuple

JOB_VERSION = 1


def fingerprint(path: str) -> dict:
    st = os.stat(path)
    return {"path": os.path.abspath(path), "size": st.st_size, "mtime": round(st.st_mtime, 3)}


def changed(fp: Optional[dict], path: str) -> bool:
    """Is the file at path a different file from the one fingerprinted (size or modification time)?"""
    if not fp:
        return False
    if not os.path.isfile(path):
        return True
    now = fingerprint(path)
    return now["size"] != fp.get("size") or abs(now["mtime"] - float(fp.get("mtime", 0))) > 0.002


def unique_path(path: str) -> str:
    """path, or path with _2, _3 ... before the extension if it already exists."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base}_{n}{ext}"):
        n += 1
    return f"{base}_{n}{ext}"


def edit_inputs(a) -> List[str]:
    """Files an `edit` run reads, from its parsed arguments."""
    paths = [a.input] + [getattr(a, k) for k in ("cues", "fillers", "translations", "glossary", "cards", "animations")]
    paths += [clip for _at, clip in (a.insert or [])]
    return [os.path.abspath(os.path.expanduser(p)) for p in paths if p]


# --- transcript patches -------------------------------------------------------------------------

def _norm(w: str) -> str:
    return re.sub(r"[\W_]+", "", w or "").lower()


def apply_patch(words: Sequence[dict], edits: Sequence[dict], which: str,
                window: float = 0.3) -> Tuple[List[dict], int, List[dict]]:
    """Apply hand fixes to a word list (a transcript's "words"): returns (words, applied, missed).

    Each edit is one of
      {"at": 83.42, "word": "Gallery", "set": {"e": 84.1}}    change fields of a word
      {"at": 90.0,  "word": "um", "delete": true}              remove a word
      {"insert": {"w": "so", "s": 91.2, "e": 91.5}}           add a word the transcript missed
    plus "which": "transcript" | "verbatim" | "both" (default both). A word is found by its start
    time (nearest within `window` seconds of "at") and, if "word" is given, its text (case and
    punctuation ignored), so a patch still finds its word after the audio is transcribed again.
    """
    out = [dict(w) for w in words]
    applied, missed = 0, []
    for ed in edits:
        if ed.get("which", "both") not in ("both", which):
            continue
        if "insert" in ed:
            w = dict(ed["insert"])
            if not {"w", "s", "e"} <= set(w):
                missed.append(ed)
                continue
            w.setdefault("p", 1.0)
            out.append(w)
            out.sort(key=lambda x: x["s"])
            applied += 1
            continue
        at, text = float(ed.get("at", -1)), _norm(ed.get("word", ""))
        cands = [(abs(w["s"] - at), i) for i, w in enumerate(out)
                 if abs(w["s"] - at) <= window and (not text or _norm(w["w"]) == text)]
        if not cands or not ("set" in ed or ed.get("delete")):
            missed.append(ed)
            continue
        i = min(cands)[1]
        if ed.get("delete"):
            out.pop(i)
        else:
            out[i].update({k: v for k, v in ed["set"].items() if k in ("w", "s", "e", "p")})
        applied += 1
    return out, applied, missed
