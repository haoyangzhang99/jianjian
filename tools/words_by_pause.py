"""Word timings transcribed chunk by chunk between pauses (kept for older notes; the command is now
`jianjian talk transcript`, which also writes the transcript to mark).

    .venv/bin/python tools/words_by_pause.py VIDEO_OR_AUDIO -o words.json [--lang en] [--model large-v3-turbo]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jianjian.talk import transcribe_by_pause  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("media")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--lang", default=None)
    p.add_argument("--model", default="large-v3-turbo")
    a = p.parse_args()
    d = transcribe_by_pause(a.media, a.lang, a.model)
    json.dump(d, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(d['runs'])} stretches of speech, {len(d['words'])} words -> {a.out}")


if __name__ == "__main__":
    main()
