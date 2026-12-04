# Recipe: clips — series parts and highlights from a finished video

For `type: clips`, or after an `episode` that also goes to short-video feeds. When the episode is
finished, the user may want it in pieces: **series parts** (the whole episode
in 2–6 min parts, cut at topic changes) or **highlights** (the best 15–90 s moments). Picking is a
judgement made from the transcript; cutting is `JIANJIAN clips`.

1. **Get timed text for the exact video being cut.** If it is jianjian's own MP4, use
   `<out>/<name>.bilingual.srt` (already on the final timeline). If the user re-exported or joined
   parts in another editor, check the length matches and compare the audio at a few points before reusing
   those times; otherwise transcribe the video first. Times are seconds in that video.
2. **Series parts:** cut where the topic changes, 2–6 min each, so each part starts with a line a
   new viewer can follow. Name each part after its topic.
3. **Highlights:** read `docs/HIGHLIGHTS.md` and score each candidate on its five points (hook in the
   first sentence, one idea that stands alone, an emotional spike, the payoff inside the clip,
   concrete and searchable). If `editing-style.local.md` describes the show's angle (for a
   two-culture show: a concrete contrast with a verdict), rank that highest. Start on the question
   or the line that sets the moment up, not on the answer; end on the payoff, on a full sentence.
4. **Show the user a table** (time, length, first line, score and why) and wait for their pick.
   Mention clips that contain film or music: they may be flagged for copyright on Douyin/TikTok.
5. **Cut:**
   ```bash
   JIANJIAN clips "/path/to/final.mp4" --prefix ep01_ --out "/path/to/highlights" \
     "big-question=12:03.5-13:10" "story=4:10-4:31.5,4:41-5:20"
   ```
   Each edge moves to the quietest frame within 0.25 s (`--snap`), every clip gets short fades, and
   `plan.json` records where each clip came from. Several spans are joined, which drops a line in the
   middle (e.g. "let's play the clip here"). In a video with burned-in subtitles, start the next
   span after that line's subtitle has gone, or it shows over the next shot. A NOTE about an edge
   in sound means the speakers don't pause there: listen to that cut.
6. **Report** each file with its length and opening line. The source video is never changed.


Highlights for short-video feeds go out vertical at 1.2× overall: follow the show's own rule if
`editing-style.local.md` or a show skill has one. For the opening line of each clip, the hook types
in [../reference/short-video-opening.md](../reference/short-video-opening.md) apply.

Checkpoint `candidates`: the table in step 4. Don't cut before the user picks.
