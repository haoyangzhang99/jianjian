"""Safe reruns: the analysis cache belongs to one source file, hand fixes survive a new transcription,
MP4s are never overwritten and `jianjian rerun` repeats a run. No models needed (a fake recogniser)."""
import json
import os
from types import SimpleNamespace

import numpy as np

from jianjian import cli
from jianjian.edit import load_transcript
from jianjian.job import apply_patch, changed, fingerprint, unique_path


def w(t, s, e):
    return {"w": t, "s": s, "e": e, "p": 0.9}


def test_patch_sets_deletes_and_inserts_by_time_and_text():
    words = [w(" Hello", 1.0, 1.4), w(" um", 1.5, 1.7), w(" world.", 1.8, 2.1)]
    patch = [{"at": 1.05, "word": "hello", "set": {"e": 1.45}},
             {"at": 1.5, "word": "um", "delete": True, "which": "transcript"},
             {"insert": {"w": " big", "s": 1.72, "e": 1.79}, "which": "verbatim"},
             {"at": 5.0, "word": "gone", "set": {"e": 6}}]
    clean, n, missed = apply_patch(words, patch, "transcript")
    assert [x["w"] for x in clean] == [" Hello", " world."] and clean[0]["e"] == 1.45 and n == 2
    assert missed == [patch[3]]
    verb, n, _ = apply_patch(words, patch, "verbatim")
    assert [x["w"] for x in verb] == [" Hello", " um", " big", " world."] and n == 2
    assert words[0]["e"] == 1.4  # the input list is left alone


def test_unique_path_and_fingerprint(tmp_path):
    p = tmp_path / "a_edited.mp4"
    assert unique_path(str(p)) == str(p)
    p.write_bytes(b"x")
    assert unique_path(str(p)) == str(tmp_path / "a_edited_2.mp4")
    (tmp_path / "a_edited_2.mp4").write_bytes(b"x")
    assert unique_path(str(p)) == str(tmp_path / "a_edited_3.mp4")
    fp = fingerprint(str(p))
    assert not changed(fp, str(p))
    p.write_bytes(b"xy")
    assert changed(fp, str(p))


class FakeASR:
    SR = 16000

    def __init__(self):
        self.calls = 0

    def transcribe(self, audio, model_name, language, verbatim=False):
        self.calls += 1
        return {"language": "en", "model": "fake", "prompt": "en", "verbatim": verbatim,
                "duration": len(audio) / self.SR, "segments": [],
                "words": [w(" one", 0.5, 0.9), w(" two", 1.0, 1.3), w(f" run{self.calls}", 1.5, 1.8)]}

    @staticmethod
    def word_gaps(vad, words):
        return []


def run(asr, src, work, patch=(), redo=False):
    a = SimpleNamespace(whisper_model="m", lang="auto", redo_asr=redo)
    audio = np.zeros(int(os.path.getsize(src)) * 160, dtype=np.float32)  # length follows the file
    return load_transcript(asr, audio, [], a, str(work), str(src), fingerprint(str(src)), list(patch), verbatim=False)


def test_transcript_cache_is_redone_for_a_different_source_with_the_same_name(tmp_path):
    src, work = tmp_path / "talk.mov", tmp_path / "work"
    work.mkdir()
    src.write_bytes(b"a" * 100)
    asr = FakeASR()
    run(asr, src, work)
    run(asr, src, work)
    assert asr.calls == 1                       # reused
    src.write_bytes(b"b" * 120)                 # another recording saved under the same name
    tr = run(asr, src, work)
    assert asr.calls == 2 and tr["words"][-1]["w"] == " run2"


def test_hand_fixes_survive_a_new_transcription(tmp_path):
    src, work = tmp_path / "talk.mov", tmp_path / "work"
    work.mkdir()
    src.write_bytes(b"a" * 100)
    asr = FakeASR()
    patch = [{"at": 1.0, "word": "two", "set": {"e": 1.42}}]
    tr = run(asr, src, work, patch)
    assert tr["words"][1]["e"] == 1.42 and tr["patch"]["applied"] == 1
    tr = run(asr, src, work, patch, redo=True)
    assert asr.calls == 2 and tr["words"][1]["e"] == 1.42
    on_disk = json.load(open(work / "transcript.json"))
    raw = json.load(open(work / "transcript.raw.json"))
    assert on_disk["words"][1]["e"] == 1.42 and raw["words"][1]["e"] == 1.3


def test_a_cache_from_before_source_checks_is_kept_if_the_length_matches(tmp_path):
    src, work = tmp_path / "talk.mov", tmp_path / "work"
    work.mkdir()
    src.write_bytes(b"a" * 100)
    old = FakeASR().transcribe(np.zeros(100 * 160), "m", None)
    old.update(model_arg="m", lang_arg="auto", gaps={"found": [], "words_added": 0, "left": []})
    old["words"][0]["e"] = 0.95                 # hand edit made the old way, in the file itself
    json.dump(old, open(work / "transcript.json", "w"))
    asr = FakeASR()
    tr = run(asr, src, work)
    assert asr.calls == 0 and tr["words"][0]["e"] == 0.95
    assert os.path.exists(work / "transcript.raw.json")


def test_rerun_repeats_the_recorded_arguments_from_the_recorded_folder(tmp_path, monkeypatch):
    out = tmp_path / "talk_edit"
    out.mkdir()
    src = tmp_path / "talk.mov"
    src.write_bytes(b"a")
    job = {"job_version": 1, "jianjian": cli.__version__, "cmd": "edit", "cwd": str(tmp_path),
           "argv": ["edit", "talk.mov", "--preset", "shorts", "--speed", "1.2"], "inputs": [fingerprint(str(src))]}
    json.dump(job, open(out / "job.json", "w"))
    seen = {}

    def fake_edit(a):
        seen.update(cwd=os.getcwd(), input=a.input, preset=a.preset, speed=a.speed, argv=a.argv)
        return 0

    monkeypatch.setattr(cli, "cmd_edit", fake_edit)
    monkeypatch.chdir("/")
    assert cli.main(["rerun", str(out)]) == 0
    assert seen == {"cwd": os.path.realpath(tmp_path), "input": "talk.mov", "preset": "shorts", "speed": 1.2,
                    "argv": job["argv"]}
