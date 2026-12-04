"""jianjian talk (talk.py, envelope.py): the marking transcript, the plan from the speaker's edit,
cut points on the level envelope, and the word-by-word check. Synthetic audio, no models."""
import json
import subprocess

import numpy as np
import pytest

from jianjian import envelope as audio
from jianjian import talk as takes
from jianjian import talk as marking
from jianjian.util import find_ffmpeg

FF = find_ffmpeg()


def talk(spans, seconds, sr=16000, seed=1):
    """Quiet noise with louder noise in each (start, end) span: 'speech' and 'pauses'."""
    rng = np.random.default_rng(seed)
    a = rng.normal(0, 0.001, int(seconds * sr)).astype(np.float32)
    for s, e in spans:
        a[int(s * sr):int(e * sr)] += rng.normal(0, 0.1, int(e * sr) - int(s * sr)).astype(np.float32)
    return a


def test_speech_runs_bridge_short_gaps_and_keep_long_ones():
    e = audio.envelope(talk([(1.0, 2.0), (2.1, 3.0), (5.0, 6.0)], 8))
    runs = audio.speech_runs(e)
    assert len(runs) == 2
    assert abs(runs[0][0] - 1.0) < 0.06 and abs(runs[0][1] - 3.0) < 0.06
    assert abs(runs[1][0] - 5.0) < 0.06


def test_drop_points_sit_in_silence_and_keep_a_short_pause():
    # wanted 1-3, an abandoned take 4-5, the complete take from 7
    e = audio.envelope(talk([(1.0, 3.0), (4.0, 5.0), (7.0, 9.0)], 10))
    thr = audio.threshold(e)
    cs, ce, prev_end, on = takes.drop_points(e, thr, 4.0, 7.0)
    assert abs(prev_end - 3.0) < 0.06 and abs(on - 7.0) < 0.06
    assert prev_end < cs <= prev_end + takes.TAIL + 1e-6       # after the last wanted word, pause capped
    assert on - takes.LEAD - 1e-6 <= ce < on                    # before the next wanted word
    assert e[int(cs / audio.HOP)] < thr and e[int(ce / audio.HOP)] < thr


def test_plan_segments_drop_replace_and_exact_cut():
    e_main = audio.envelope(talk([(1.0, 3.0), (4.0, 5.0), (7.0, 9.0), (10.0, 12.0), (14.0, 16.0)], 18))
    e_clip = audio.envelope(talk([(1.0, 2.5)], 4, seed=2) * 0.5)  # a quieter re-recording
    ops = [{"drop": [4.0, 7.0]}, {"drop": [10.0, 14.0], "clip": "fix.mov", "say": [1.0, 2.5]}, {"cut": [15.0, 15.2]}]
    segs, rows = takes.plan_segments(ops, e_main, 18.0, {"fix.mov": e_clip}, 30)
    assert [s["src"] for s in segs] == ["source", "source", "fix.mov", "source", "source"]
    assert segs[2]["gain_db"] > 4                                # levelled up towards the recording
    assert all(abs(s["s"] * 30 - round(s["s"] * 30)) < 1e-3 for s in segs)   # on the frame grid
    kept = sum(s["e"] - s["s"] for s in segs if s["src"] == "source")
    assert 9.5 < kept < 11.5                                     # 18 s minus two takes and the 0.2 s cut
    assert segs[3]["e"] == 15.0 and segs[4]["s"] == round(round(15.2 * 30) / 30, 5)


def test_marking_make_and_diff():
    w = lambda t, s, e: {"w": t, "s": s, "e": e}
    words = [w("On", 1.0, 1.2), w("one", 1.2, 1.4), w("line,", 1.4, 1.8), w("On", 3.0, 3.2), w("line", 3.2, 3.5),
             w("one.", 3.5, 3.9), w("Easy.", 4.2, 4.6), w("Go", 65.0, 65.2), w("back", 65.2, 65.4), w("to", 65.4, 65.5),
             w("the", 65.5, 65.6), w("line.", 65.6, 66.0)]
    lines = marking.lines_from_words(words)
    assert [l["text"] for l in lines] == ["On one line,", "On line one.", "Easy.", "Go back to the line."]
    text = marking.render_transcript(lines)
    assert "L001 [0:01] On one line," in text and "L004 [1:05] Go back to the line." in text
    flagged = text.replace("L001 [0:01] On", "L001 [0:01] 🔁 On")
    edited = flagged.replace("L001 [0:01] 🔁 On one line,\n", "").replace("to the line.", "to line.\nfixed at /tmp/redo.mov")
    r = marking.diff(flagged, edited)
    assert [d["line"] for d in r["deleted"]] == [1]
    assert r["changed"][0]["line"] == 4 and r["changed"][0]["after"] == "Go back to line."
    assert r["notes"] == [{"after_line": 4, "text": "fixed at /tmp/redo.mov"}]
    assert r["kept"] == 3 and r["of"] == 4


def w(t, s, e):
    return {"w": t, "s": s, "e": e}


WORDS = [w("On", 1.0, 1.2), w("one", 1.2, 1.4), w("line,", 1.4, 1.8),          # L001 false start
         w("On", 3.0, 3.2), w("line", 3.2, 3.5), w("one.", 3.5, 3.9),          # L002
         w("Easy.", 4.2, 4.6),                                                  # L003
         w("Go", 6.0, 6.2), w("back", 6.2, 6.4), w("to", 6.4, 6.5), w("the", 6.5, 6.6), w("line.", 6.6, 7.0),
         w("Done.", 9.0, 9.4)]


def test_chinese_lines_have_no_spaces_and_end_at_chinese_punctuation():
    ws = [w("我们", 0.0, 0.3), w("今天", 0.3, 0.6), w("讲", 0.6, 0.8), w("AI", 0.8, 1.0), w("。", 1.0, 1.0),
          w("好", 1.2, 1.4)]
    assert [x["text"] for x in takes.lines_from_words(ws)] == ["我们今天讲AI。", "好"]
    assert takes.join_words(["use", "AI", "tools"]) == "use AI tools"


def test_plan_drops_deleted_lines_and_leaves_the_rest_to_decide(tmp_path):
    orig = takes.render_transcript(takes.lines_from_words(WORDS))
    # the agent split nothing but fixed a name; the speaker deleted L001 and L003, cut "the" in L004
    # and wrote a re-recorded clip's path under L005
    clip = tmp_path / "redo.mov"
    clip.write_bytes(b"x")
    edited = (orig.replace("L001 [0:01] On one line,\n", "").replace("L003 [0:04] Easy.\n", "")
              .replace("to the line.", "to line.").replace("L005 [0:09] Done.", "L005 [0:09] Done.\nredo.mov"))
    plan = takes.draft_plan(orig, edited, WORDS, 10.0, "/v/talk.mov", str(tmp_path))
    assert [(op["drop"], op["lines"]) for op in plan["ops"]] == [([1.0, 3.0], ["L001"]), ([4.2, 6.0], ["L003"])]
    words_todo = [t for t in plan["todo"] if "words" in t]
    assert words_todo[0]["words"] == "the" and words_todo[0]["suggest"]["cut"] == [6.46, 6.58]
    clip_todo = [t for t in plan["todo"] if "clip" in t.get("suggest", {})]
    assert clip_todo[0]["lines"] == ["L005"] and clip_todo[0]["suggest"]["drop"] == [9.0, 10.0]


def test_plan_survives_lines_the_agent_split_and_renumbered():
    orig = ("L001 [0:01] 🔁 On one line,\n\nL002 [0:03] ✅ On line one.\n\nL003 [0:04] Easy.\n\n"
            "L004 [0:06] Go back\n\nL005 [0:06] to the line.\n\nL006 [0:09] Done.\n")
    edited = orig.replace("L004 [0:06] Go back\n\n", "")
    plan = takes.draft_plan(orig, edited, WORDS, 10.0, "v.mov", ".")
    assert [op["drop"] for op in plan["ops"]] == [[6.0, 6.4]]


def test_verify_points_at_a_half_word_next_to_a_cut():
    kept = ["On line one.", "Go back to the line."]
    heard = [w("On", 0.2, 0.4), w("line", 0.4, 0.7), w("one.", 0.7, 1.1), w("Go", 1.5, 1.7), w("back", 1.7, 1.9),
             w("to", 1.9, 2.0), w("line.", 2.1, 2.5)]
    r = takes.verify(kept, heard, cuts=[2.05])
    assert r["match"] < 1 and len(r["differences"]) == 1
    d = r["differences"][0]
    assert d["expected"] == "the" and d["near_cut"]
    assert takes.verify(kept, heard[:3] + [w("Go", 1.5, 1.7), w("back", 1.7, 1.9), w("to", 1.9, 2.0),
                                           w("the", 2.0, 2.1), w("line.", 2.1, 2.5)], [1.3])["differences"] == []


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
def test_talk_plan_and_assemble_commands(tmp_path, capsys):
    from jianjian.cli import main
    src = tmp_path / "talk.mov"
    wav = tmp_path / "talk.wav"
    import wave
    a = (talk([(1.0, 1.8), (3.0, 3.9), (4.2, 4.6), (6.0, 7.0), (9.0, 9.4)], 10) * 32767).astype(np.int16)
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(a.tobytes())
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=10", "-i", str(wav),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    d = tmp_path / "talk_talk"
    d.mkdir()
    lines = takes.lines_from_words(WORDS)
    (d / "transcript.orig.md").write_text(takes.render_transcript(lines))
    (d / "transcript.md").write_text(takes.render_transcript(lines).replace("L001 [0:01] On one line,\n", ""))
    json.dump({"words": WORDS, "duration": 10.0}, open(d / "words.json", "w"))
    json.dump({"source": str(src), "duration": 10.0}, open(d / "talk.json", "w"))
    assert main(["talk", "plan", str(src)]) == 0                  # the video finds its _talk folder
    plan = json.load(open(d / "plan.json"))
    assert plan["ops"][0]["lines"] == ["L001"] and plan["todo"] == []
    assert main(["talk", "assemble", str(d)]) == 0
    out = d / "assembled.mov"
    from jianjian.media import probe
    assert 7.5 < probe(str(out)).duration < 8.8                   # about 2 s of the false start gone
    segs = json.load(open(d / "assembled.segments.json"))
    assert len(segs) == 2 and json.load(open(d / "talk.json"))["assembled"] == str(out)
    plan["todo"] = [{"lines": ["L004"], "note": "x"}]
    json.dump(plan, open(d / "plan.json", "w"))
    with pytest.raises(SystemExit):
        main(["talk", "assemble", str(d)])
