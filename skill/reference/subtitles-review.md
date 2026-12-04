# Review subtitles (recommended before publishing)

Do this after the filler review ([fillers-review.md](fillers-review.md)), once the cut is final, so subtitle fixes aren't redone after
fillers are removed.

The automatic subtitles are well timed but not publish-ready: expect wrong proper names (film
titles, people, brands), a few mishearings, and about 1 in 10 lines mistranslated. Review all of
`cues.json`, then rerun with `--cues` as below. That rerun only rebuilds the subtitles and MP4, about
2 min for 15 min of video. Don't put names into the transcription prompt: it made Whisper loop.


- **Translations**: read `<out>/cues.json` (fields: id, lang, text, translation). Fix weak lines and
  write `{"<id>": "better translation", ...}` to `<out>/fixes.json`, then rerun with
  `--translations <out>/fixes.json` (fast: transcription is cached).
- **Transcript typos / names**: in a copy of cues.json, fix `text` (and its `translation`) and rerun
  with `--cues reviewed.json`. Translations you write there are kept; lines with an empty
  `translation` are translated again locally. Don't change ids or timings.
- **Explainer cards** (secondary feature): read the transcript (`<out>/<name>.original-timeline.srt`),
  pick a few terms a general audience wouldn't know, and write `cards.json`:
  `[{"at": <source seconds>, "duration": 6, "title": "术语", "text": "一句话解释"}]` then rerun with
  `--cards cards.json`. Keep it to a handful; cards appear top-right and are editable text in the editor (a second subtitle layer in Kdenlive).
