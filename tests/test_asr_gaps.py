"""B6: speech the whole-file transcript has no words for is found and refilled."""
from jianjian.asr import merge_words, word_gaps


def w(s, e, t="x"):
    return {"s": s, "e": e, "w": t, "p": 0.9}


def test_a_dropped_sentence_inside_speech_is_found():
    vad = [(0.0, 20.0)]
    words = [w(0.2, 0.6), w(0.7, 1.2), w(9.0, 9.4), w(19.0, 19.5)]
    assert word_gaps(vad, words) == [(1.5, 8.7), (9.7, 18.7)]


def test_short_pauses_and_silence_are_not_gaps():
    vad = [(0.0, 3.0), (4.0, 5.0), (10.0, 12.0)]  # 1 s of speech in 7 s with no words: a cough, a breath
    words = [w(0.1, 1.0), w(2.0, 2.9), w(10.1, 11.8)]
    assert word_gaps(vad, words) == []


def test_a_missing_passage_split_by_vad_into_short_pieces_is_found():
    # VAD splits a sentence at every breath: no piece is 3 s long, together they are
    vad = [(0.0, 1.0), (1.4, 3.0), (3.4, 5.2), (5.5, 7.5), (8.0, 10.0)]
    words = [w(0.1, 0.9), w(8.1, 9.9)]
    assert word_gaps(vad, words) == [(1.4, 7.5)]


def test_merge_words_drops_refilled_words_that_overlap_existing_ones():
    old = [w(0.0, 1.0, "a"), w(5.0, 6.0, "d")]
    new = [w(0.5, 1.2, "a2"), w(2.0, 2.5, "b"), w(3.0, 3.5, "c")]
    assert [x["w"] for x in merge_words(old, new)] == ["a", "b", "c", "d"]
