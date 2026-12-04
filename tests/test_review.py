"""After the cut: the places to listen to first and the checks behind them (review.py)."""
from jianjian import review as rv
from jianjian.cuts import KeepRange, TimeMap, keep_ranges_from_cuts
from jianjian.report import write_report_md


def w(t, s, e):
    return {"w": t, "s": s, "e": e}


def test_eaten_words_counts_only_pause_cuts():
    words = [w(" so", 1.0, 1.3), w(" um", 2.0, 2.3), w(" really", 3.0, 3.5), w(" fine", 5.0, 5.1)]
    cuts = [(1.9, 2.4), (3.05, 3.5), (5.0, 5.08)]
    meant = [(1.9, 2.4)]                         # the filler: meant to go
    eaten = rv.eaten_words(words, cuts, meant)
    assert [x["word"] for x in eaten] == ["really"]  # "fine" lost only 0.08 s: below the minimum


def test_short_leftover_next_to_a_content_cut():
    cuts = [(2.0, 6.0), (6.5, 7.0), (10.0, 10.6), (11.0, 12.0)]
    keeps = keep_ranges_from_cuts(cuts, 20.0, 30)
    left = rv.short_leftovers(keeps, content=[(2.0, 6.0)])
    assert [(round(k.src_start, 2), round(k.src_end, 2)) for k in left] == [(6.0, 6.5)]  # not 10.6-11.0


def test_uncovered_speech_in_edit_time():
    keeps = keep_ranges_from_cuts([(4.0, 6.0)], 20.0, 30)
    tm = TimeMap(keeps)
    vad = [(1.0, 3.0), (7.0, 12.0)]              # edit time: 1-3 and 5-10 (2 s cut before it)
    cues = [(1.0, 3.0), (5.0, 7.0)]              # nothing on screen 7-10 in the edit
    bare = rv.uncovered_speech(vad, tm, 1.0, cues)
    assert bare == [(7.0, 10.0)]
    assert rv.uncovered_speech(vad, tm, 2.0, [(0.5, 1.5), (2.5, 5.0)]) == []  # same at 2x, all covered


def test_listen_points_rank_and_merge_moments():
    keeps = keep_ranges_from_cuts([(4.0, 6.0)], 20.0, 30) + [KeepRange(0, 3.0, 18.0, media=1)]
    tm = TimeMap(keeps[:-1])
    pts = rv.listen_points(tmap=tm, speed=1.0, keeps=keeps, cuts=[(4.0, 6.0)], content=[(4.0, 6.0)],
                           eaten=[{"word": "x", "start": 4.2, "end": 4.6, "cut_seconds": 0.4}],
                           uncovered=[(12.0, 14.0)])
    assert [p["t"] for p in pts] == [4.0, 18.0, 21.0, 12.0]
    assert "took out the word" in pts[0]["why"]    # the content cut at the same moment is merged into it
    assert rv.clock(83.44) == "1:23.4"


def test_report_lists_the_places_in_edit_time(tmp_path):
    p = tmp_path / "report.md"
    write_report_md(str(p), {"input": "v.mp4", "media": {"duration": 60.0}, "cuts": {"preset": "shorts"},
                             "review": {"listen": [{"t": 75.3, "rank": 2, "why": "content cut: 3.0s taken out"}],
                                        "eaten_words": [], "short_leftovers": [], "uncovered_speech": []}})
    text = p.read_text()
    assert "## Listen to these first" in text and "**1:15.3** — content cut" in text
