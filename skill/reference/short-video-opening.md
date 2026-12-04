# Short-video platforms: plan the first 30 seconds

If the video is for Douyin (抖音), Xiaohongshu (小红书), Kuaishou, WeChat Channels (视频号), Shorts,
Reels or TikTok, suggest this opening structure together with the confirmation sheet, and build the
deliverable to it. These feeds
rank on completion, engagement and share rate, and the opening decides whether people stay.

**Speed: a short-video solo talk (口播) always goes out at 1.2× overall, relative to the raw
recording.** Don't ask; the brief sets it and the sheet says so. A plain edit or an
overlay edit (`--animations`): add `--speed 1.2`. The small-window layout ([small-window.md](small-window.md)): build and render
at 1.0, then speed up the final render ([small-window.md](small-window.md), step 7). Plan the length on the sped-up time: a 3:33 cut
is 2:57 at 1.2×. Conversations and podcasts keep their own pace (≤ 1.15, [flags.md](flags.md)); highlights from them
follow their show's rule.

**Loudness:** with `--preset shorts` the MP4 is normalised to -14 LUFS (true peak -1.5 dBTP), the
level these feeds play at; a phone recording can be near -33 and sounds weak without it. With
another preset add `--loudness -14` for a short video. `report.md` gives the MP4's loudness either way.

| By | Goal | How |
|---|---|---|
| 0–3 s | **Hook** | One of three: a counter-intuitive claim (反常识); suspense: a striking result without the how (设置悬念); credentials + result, then empathy with the viewer's problem (身份 + 成绩) |
| 15 s | **Deliver value** | The first concrete tip or core insight, so staying feels worth it (值回票价) |
| 30 s | **Show the structure** | Say what the video covers and what the viewer gets, e.g. "今天分享三点：第一…第二…第三…" |

1. Run the edit once with `--cut-fillers` (the transcript is cached for reruns). Read
   `<out>/<name>.original-timeline.srt`.
2. Show the user an opening plan: the line that will open the video and its hook type, the value
   line, the roadmap line (source timestamps for each), and what gets cut to bring them forward:
   greetings, "大家好我是…", setup chatter, warm-up before the point. Content cuts are judgment
   calls, so wait for the user's OK.
3. Apply it: in `<out>/fillers.json`, add `{"words": [i, j], "kind": "restart", "cut": true}` for
   each span to remove (indices into `work/transcript_verbatim.json`), then rerun with
   `--fillers <out>/fillers.json`. If the user didn't ask for filler cuts, set the automatic
   candidates to `"cut": false`.
4. Check the edited timeline (`<out>/<name>.zh.srt` or `.bilingual.srt`, already speed-adjusted):
   hook within the first second, value by 15 s, roadmap by 30 s. Put these three times in your report.
5. If the best hook comes later in the recording, open on it with a cold open:
   `--hook START-END` (source time from `original-timeline.srt`, seconds or m:ss; repeat the flag
   for several spans, played in the given order). Take START and END from the line's cue times so
   the hook starts and ends on whole words; jianjian logs a NOTE when a bound falls inside a word.
   By default the hook plays first and again at its original place (`--hook-mode teaser`, like a
   精彩预告); `--hook-mode move` plays it only at the start. Ask which the user wants: a teaser
   repeats the line, a move takes it out of its context. Pauses and fillers inside the hook stay
   cut, its subtitles appear at 0 s, and the project, MP4 and checks all follow the new order. If the
   recording has no usable hook, offer to record a 3-second hook line to add in the editor, or
   (weaker) a card at 0 s with the hook as text (`--cards`, see [subtitles-review.md](subtitles-review.md)). Never claim the structure is
   met when it isn't.
