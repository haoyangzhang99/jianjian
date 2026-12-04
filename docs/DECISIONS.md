# Design decisions

Why jianjian works the way it does. Most entries come from testing the pipeline on a real
15-minute, two-speaker English conversation recorded on a video call, on an Apple Silicon Mac.
Read this before "simplifying" something: several obvious-looking alternatives
were tried and failed.

## Before an edit: four questions, a brief, a confirmation

- **The agent asks about the video, not about parameters.** Beginners can't answer "which pause
  preset?" or "max pause in seconds?"; they can answer what kind of video it is, where it goes,
  how clean it should be and which subtitles. `jianjian intake` holds those four questions (with
  options in Chinese and English, a recommendation and the reason) so every agent asks the same
  ones, and only the ones the files and a planning tool's `brief_answers.json` leave open.
  Style, pace and visuals are chosen later, from screenshots or a short sample.
- **The settings follow from the answers** (`brief.settings`): a short-video talk is `shorts` at
  1.2× and −14 LUFS, a long-form talk `youtube` at 1.0×, a conversation `conversation` at 1.05×;
  `clean: fillers` adds `--cut-fillers`. Flags on the command line still win.
- **Nothing is edited before a yes.** `jianjian brief` writes `brief.json` with a confirmation sheet
  (what will be done, what won't, what the user has to do, roughly how long) that the agent passes
  on word for word; `brief --confirm` records the yes, and `edit` refuses an unconfirmed brief.
  Without a brief, `edit` needs explicit settings, as before, so reruns and scripts keep working.
- **"Listen to these first" instead of "listen to the cuts".** A 15-minute conversation has a few
  hundred cuts; a beginner listens to none or all. review.py ranks the moments likely to sound
  wrong (a word a pause cut took out, a scrap under 0.8 s next to a content cut, content cuts,
  edges still in sound, joins around inserts and the cold open, speech without subtitles), merges
  those within a second of each other and gives them in the exported video's time. The three
  checks replace what used to be done by ear or with a one-off script.
- **Checkpoints are part of the brief:** each video type lists where the job stops for the user
  (the marked transcript, the content cuts, a style choice, a sample, the subtitles, the result),
  and report.md repeats them.

## Output: an MP4, and a Kdenlive project on request

- **The MP4 is the default and the only required output.** Most people only want a file to post and
  never open a project; the agent asks whether they want one to adjust by hand and passes
  `--project kdenlive` if so. (Before 2026-12 the default was project + MP4, and `--no-draft` gave
  an MP4 only; it is still accepted and does nothing.)
- **Kdenlive is the one editor project.** It is open source (GPL-3; jianjian only writes a file for
  it, so its MIT license is unaffected) and its project format is plain MLT XML: no encryption, no
  reverse-engineered library, and nothing that breaks when the app updates. Considered: Shotcut (also MLT, weaker subtitle styling), OpenShot (slow on long
  timelines), OpenCut (being rewritten, no project file or API yet), OpenFilm (an HTML motion-graphics
  tool, not frame-exact for hundreds of cuts).
- **Written as Kdenlive document version 1.1** (Kdenlive 23.04 to 26.08), modelled on Kdenlive's own
  test projects: a bin, one sequence tractor with A1 / V1 / V2, and the project tractor. Each keep
  range is a picture clip on V1 and a sound clip on A1 grouped as an `AVSplit`, like a clip Kdenlive
  splits itself; frame positions use the same keep ranges as the MP4.
- **Subtitles are the MP4's .ass file**, copied to `<project>.kdenlive.ass`, the name Kdenlive
  reads for a project's subtitle track; an `avfilter.subtitles` filter on the sequence makes
  Kdenlive load it and lets melt draw it. The bilingual lines keep their inline styles and the
  cards become a second subtitle layer, all editable in Kdenlive.
- **`--speed` uses timewarp clips without pitch keeping.** With `warp_pitch=1` MLT runs Rubber Band,
  whose ~110 ms latency it reports but doesn't compensate: a 1.05× test project was 100–120 ms out
  of sync, while without it every probe was within 30 ms. A 5 % pitch rise (0.8 semitone) is less
  noticeable than lips 3 frames ahead of the voice. Positions are rounded from the running total so
  the rounding never adds up.
- **Only fade-outs at joins, one frame long.** MLT applies volume per frame, so a fade-in would
  silence each clip's first frame (33 ms of speech); a fade-out ramps down within the last frame.
- **A new project per run, never an overwrite,** in the output folder (`_2`, `_3` on a name clash):
  the user may have edited the previous one.
- **Checked by re-reading it** (`validate.check_project`: clip positions, lengths and in points
  against the keep ranges, A1 under V1, animations, subtitle file, media). The tests also render a
  project with melt and check the sound is in sync. `kdenlive --render` can't be used for this: it
  crashes on any project with subtitles.
- **On macOS 27 use Kdenlive 25.12.2.** 26.04.3 and 26.08.2 (Qt 6.11) crash at startup in Qt's
  cursor code with or without a project; 25.12.2 (Qt 6.10) opens the generated projects. `doctor`
  warns.

## Jianying drafts (removed 2026-12)

- **Jianying (剪映专业版) drafts were removed.** jianjian wrote new plaintext drafts with a vendored
  copy of pyJianYingDraft. Jianying encrypts a draft once it saves it, the format is undocumented,
  any Jianying update could break it, export couldn't be automated on macOS, and the draft had to
  be kept in step with the MP4 and the Kdenlive project in every feature (cuts, inserts,
  animations, speed). The MP4 covers what people used it for; anyone who wants Jianying's music
  or stickers can drop the MP4 into Jianying. The pitfalls learned are kept in docs/PITFALLS.md →
  History; the code is in the git history before this change.

## Transcription (faster-whisper)

- **The style prompt is sent as `hotwords`, not `initial_prompt`.** With
  `condition_on_previous_text=False`, faster-whisper only uses `initial_prompt` for the first 30-s
  window; everything after it came out lowercase and unpunctuated. Hotwords go with every window.
- **The prompt language is chosen by sampling.** Language detection on 8 windows spread over the
  file picks an English, Chinese or bilingual prompt. A bilingual prompt on an English-only
  episode hurt punctuation.
- **No names or terms in the prompt.** Tested: a list of names in `hotwords` leaked into the
  transcript as text and set off a repetition loop (the same title over and over) that swallowed
  about 30 s of real speech. Fix names during review instead (`--cues`).
- **PyAV is pinned below 17.** faster-whisper 1.2.1 passes `metadata_errors=` to `av.open`, which
  PyAV 19 removed.

- **Gaps are refilled chunk by chunk, not by transcribing everything chunk by chunk.** A whole-file
  pass reads better (more context, fewer single-word errors) but now and then drops whole sentences.
  So the whole-file transcript stays, and only stretches where the speech detector heard 3 s or more
  of speech with no word are transcribed again on their own. Speech is summed over the detector's
  regions, because it splits a sentence at every breath and no single region was 3 s long.

- **The cache belongs to a source file, by size and modification date.** Not a content hash: hashing
  a 10-GB recording takes longer than the VAD it protects. A copy gets a new date and is analysed
  again, which costs minutes and is never wrong. Caches from before the check are kept when their
  audio length matches the source's, so existing projects aren't transcribed again.
- **Hand fixes are a patch, not edits to the transcript.** The raw recogniser output is the cache
  (`work/*.raw.json`); `work/transcript.patch.json` is applied on every run and the result written
  to `work/transcript.json`, which everything else reads. Words are found by start time and text,
  not by index, so a patch survives a new transcription; fixes that find no word are reported.

## Scripted solo talks (`jianjian talk`, skill/reference/marking-transcript.md)

- **The speaker chooses the takes, on paper.** Which of two readings is better can't be told from
  a transcript, and a misread word with no retake is their decision (keep, cut the sentence, or
  record it again). So the agent's job is a complete, flagged transcript; the cut follows the
  speaker's edit of it. It is the recommended default for a scripted talk, offered before the
  cut, not forced.
- **The transcript for marking is made chunk by chunk between pauses.** A whole-file pass skipped
  retakes after long pauses; a transcript that misses a take can't be marked.
- **Deleted takes are removed by assembling a new source, not by word indices.** Retakes hidden
  from the whole-file transcript have no indices, re-recorded sentences have to go in at the same
  place, and `--insert` clips are neither sped up nor subtitled. The assembled file is an ordinary
  recording, so pause cutting, speed and checks work unchanged.
- **Cut points come from the level envelope.** Word times near a retake were up to a second off.
  The assembled source is then checked word by word against the text that should remain.
- **One folder, five commands** (`jianjian talk transcript / diff / plan / assemble / verify`,
  `<video>_talk/`), replacing scripts the agent strung together and a comparison it wrote by hand
  each time. `plan` turns whole deleted lines into drops itself; words deleted inside a line and
  re-recorded clips go under `todo`, and `assemble` refuses while any is left: those need a person
  or an agent to look. Lines are matched to words on their characters, not their numbers, so a
  transcript the agent split, merged or corrected still maps onto the recording. `verify` lists
  differences within a second of a cut first; the rest is usually the recogniser.

## Pauses and cuts

- **Every cut edge is checked against the audio** (`jianjian/edges.py`), because neither the
  speech detector nor Whisper marks where sound really stops. Only the kept side of an edge has to
  be quiet: 45 dB below the speech level for pause cuts (30 dB still let a listener hear a soft tail
  being chopped). Filler cuts move their edges at most 70 ms inward and fall back to the valley
  between filler and word; they are never dropped, since leaving glued fillers in bothered the
  listener more. Loudness ignores digital silence (video-call apps mute the line between words).
  Every cut gets a 15-ms fade. Tuned by listening tests on a 15-minute recording: the final
  version is 12 s longer than before and keeps the cut-off tails.
- **Long word spans are checked against the speech detector.** Word spans are added to the speech
  detector's output to protect quiet words it missed, but Whisper stretches some words over the
  next pause. Spans over 0.6 s now count only where speech was detected, with 80 ms of air; one
  with no detected speech stays whole. On a 55-minute test this removed 30 s of dead air and
  no real words.
- **The frame rate follows the source** (rounded: 29.97 → 30, 59.94 → 60; 30 for anything that
  isn't a standard rate). It used to be 30 always, which turned a 60-fps phone talk into 30 fps
  and made a visuals render at 60 disagree with the edit by one frame per cut. A rerun of an older
  job without `--fps` now gets the source's rate.
- **Cuts are snapped to the frame grid** (1/fps), and the Kdenlive project, the render and the subtitles all
  use the same keep ranges, so nothing drifts over hundreds of cuts.
- **Presets come from common tools.** Mubert Cast defaults to pauses over 0.5 s shortened to 0.3 s;
  FireCut suggests 750 ms with 250 + 250 ms padding; AutoCut calls 0.3–0.5 s ideal for YouTube;
  auto-editor keeps 0.2 s each side; Descript's example is over 750 ms to 200 ms; Chinese 口播
  guidance keeps 0.2–0.8 s (0.8–1.2 s for interviews). There is **no default preset**: the right
  pace depends on the video, so the tool requires `--preset` and agents ask the user first.

## Short-video openings (Douyin / Xiaohongshu / Shorts)

- **The first 30 seconds follow a 3 / 15 / 30 plan:** a hook in the first 3 s (counter-intuitive
  claim, suspense, or credentials + result), real value by 15 s, and the video's structure stated
  by 30 s. It comes from creator advice on short-video feeds, which rank on completion, engagement
  and share rate, so the opening decides retention. Agents suggest it for these platforms and
  build the deliverable to it (skill/reference/short-video-opening.md).
- **Preamble is removed with content cuts.** Preamble and warm-up are removed as reviewed
  `restart` spans in `fillers.json`, which already cut cleanly and keep subtitles in sync.
- **A later hook is brought forward with a cold open (`--hook START-END`).** The keep list is then
  no longer in source order: the hook's keep ranges (pauses and fillers inside it stay cut,
  bounds on the frame grid) come first, then the whole edit. The default repeats the hook at its
  original place (a teaser, the usual cold open; the user chose this default); `--hook-mode move`
  removes it there. Every stage reads the same reordered list, split into source-ordered runs
  (`cuts.source_runs`): the Kdenlive project and the checks already worked clip by clip; the subtitle and
  card mapping (`TimeMap`) maps a line into every run that plays it, so a teaser line appears
  twice; the audio is streamed once per run; and FFmpeg gets one input per run, joined with
  `concat`. A single `select` keeps frames in source order and can't jump back, and a `split`
  of one input into several `select` branches has to hold back the main branch's raw frames
  while the hook plays, up to the hook's position in the source. Each later input
  opens with a fast seek 2 s before its run, and its timestamps are shifted back so the frame
  grid and the `select` times stay in source time.

## Filler words (`--cut-fillers`)

- **A second, verbatim transcript.** Whisper drops "uh/um" when it punctuates. A prompt written
  full of fillers makes it keep them (25 instead of 3 in a 3-minute test) without the prompt
  leaking. Subtitles still come from the clean transcript.
- **Fillers are re-located on the waveform.** Whisper puts a filler in the right gap but its
  timestamps for it are often 0.1–0.5 s off (some "uh"s came out 40 ms long). Cutting Whisper's
  span left the sound audible: re-transcribing the edit still heard 101 of 118. Cutting the voiced
  burst between the neighbouring words instead brought that down to 13–16, with 0 real words cut.
- **Only hesitations and stutter repeats are cut automatically.** "like", "so", "you know" can
  carry meaning ("I like this song", "so important", "I don't think so"); they are listed for
  review. Review also catches "repeats" that are really two speakers echoing each other.
- **Cuts never reach into neighbouring words** and are snapped inward to the frame grid. Every cut
  gets a short audio fade (6 ms in the MP4) so cuts inside speech don't click.
- **Subtitles follow the cut.** Removed repeats, discourse words and restarts also leave the
  English subtitle text; reviewed translations that may now say too much are flagged.
- `tools/verify_words.py` re-transcribes an edit and reports real words cut and fillers left.

## Content cuts and B-roll

- **Content cuts are suggested, never automatic.** A comparison with a person's own edit of a
  15-minute recording showed they removed about 94 s of content (preamble, logistics, word
  searches, back-and-forth, restarts, an unfinished ending, one backstory detail). `content.py`
  suggests these with a reason (10 of the person's 12 cuts were found; the backstory and an
  abandoned phrase with no trace in the words were not), in fillers.json with `cut: false`, because
  they are editorial judgement and the detectors have false positives (lists, plain repetition).
- **Stutters across a filler** ("they, uh, they") are cut like adjacent ones; word restarts
  ("re-, re-, uh, remember") are only suggested ("the, there" can be two words).
- **B-roll markers** flag requests to show something ("put the clip here") in `report.md`.
- **Inserted clips (`--insert AT=CLIP`)** are converted once (`inserts.py`) and then treated as a
  second source: a keep range carries `media` (0 = the recording, n = clip n), so the Kdenlive project, the
  render (one input per run), the audio and the checks need no special case. The clip is slowed by
  `--speed` when converted, so the global speed-up plays it at its normal speed: a film scene isn't
  sped up with the talk. It is scaled to fit and padded (a crop would cut off the film's subtitles), and
  its loudness is matched to the recording's integrated loudness, capped so peaks stay under -1 dBFS.
  The clip goes in where its moment plays; a moment inside a cut snaps to the cut, so give the end
  of the sentence before it.

## Explainer animations (`--animations`)

- **HyperFrames draws them** (HTML + GSAP rendered frame by frame in headless Chrome; Apache-2.0,
  so the open-source repo can depend on it; pinned to one version so a re-render looks the same).
  Considered: Remotion (company licence needed above 3 people), anything2explainer (non-commercial
  licence, and it builds its own TTS voiceover instead of following a recording), Manim (maths
  diagrams, not general explainers).
- **The agent writes the pages; jianjian owns the timing.** Times in animations.json are source
  seconds, like cards. jianjian maps them through the cuts, cold open and `--speed` and hands them to
  the page as `window.jianjian` (beats, words, duration) before its scripts run, so a page never
  holds an edit-dependent time and a re-edit only re-renders it.
- **A transparent overlay, not an insert.** The talk keeps playing; the clip (ProRes 4444 with alpha,
  the size of the video) goes on an `animations` video track above the recording in the Kdenlive project,
  under the text tracks, and is overlaid in the MP4 before the subtitles are burned in. One
  animation at a time: an earlier one ends where the next starts.
- **Clips live in `<out>/animations/`** because a Kdenlive project points at them, named by a hash of the page
  as rendered (timing included) and its `assets/`: a rerun reuses an unchanged clip, and a changed
  one gets a new file instead of replacing the clip an earlier project uses. They are large
  (ProRes 4444: about 140 MB per 30 s at 1080p).

## Full-screen visuals (`jianjian visuals`)

- **One page for the whole video**, not clips over the recording: the speaker moves between full
  frame, a big window and a small one, which an overlay can't do. The page plays the edit's MP4 (made
  with `--no-burn`) and its sound, and draws its own subtitles from the edit's `.srt`.
- **Scenes are timed by words, not seconds.** An anchor is a phrase as spoken, found in the
  transcript and mapped through the cut and the speed, so a re-cut moves the scenes with the words.
  A missing anchor stops the build and names the scene.
- **The look is a template folder, the behaviour is shared.** `templates/runtime.js` (speaker states,
  scene fades, the `data-*` animations, the progress line) goes into every page; a template only
  has the HTML and CSS. The bundled `plain` template is deliberately neutral; a personal look lives
  in the user's own folder and is passed with `--template`.
- **The page is 1920×1080 or 1080×1920 whatever the source**, so a template's sizes in pixels hold
  for a 4K phone recording too; the speaker video is scaled to the page when it is cut.

- **Language versions are renders of one project**, not separate projects: the scenes, their
  timing and the speaker are shared, and each text is written once with both languages
  (`<t en zh>`). A version shows its own subtitles and its own text, so an English video never
  shows Chinese on the page and the other way round.

## Clips and highlights (`jianjian clips`)

- **Picking is judgement, cutting is a tool.** Clipping services score moments with opaque models;
  what they publish (hook, flow, value, trend) matches research and practitioner advice, collected
  with a sample of real channels in [HIGHLIGHTS.md](HIGHLIGHTS.md). jianjian doesn't score
  automatically: the agent reads the transcript, scores candidates on that checklist, and the
  user approves before anything is cut.
- **Re-encode, don't stream-copy.** Stream copy can only cut at keyframes (seconds apart);
  re-encoding starts each clip on the chosen frame.
- **Edges go to the quietest frame within 0.25 s**, measured on the video's own audio, because
  subtitle and word times are only roughly right; a short fade covers a cut where speakers run
  straight on. A clip may join several spans, so a line in the middle can be left out.

## Subtitles and translation

- **Cue splitting:** an English "." ends a cue (except abbreviations like "U.S."); English cues may
  be about 1.6× longer than Chinese ones; one- or two-word scraps merge into a neighbouring cue.
- **Translation is one sentence per request** with the neighbouring sentences as context, then
  split back over that sentence's cues at word boundaries (jieba), preferably at punctuation.
  Translating cue by cue, or several numbered sentences per request, let the model shift text into
  a neighbouring line, and every later line of the batch slid by one.
- **Automatic subtitles still need a review pass** before publishing: proper names, a few
  mishearings and roughly one mistranslated line in ten. The review edits `cues.json` and reruns
  with `--cues`.

- **Vertical subtitles are sized by the short side and sit at chest height.** A 1080x1920 video gets
  the same 54-px first line as a 1920x1080 one (16 Chinese characters fit), with the bottom edge near
  y 1540 and a 150-px right margin: short-video apps draw the caption over the lower fifth and their
  buttons down the right edge.
- **Three subtitle looks, not a style editor** (`--sub-style outline | box | bold`): neutral, readable
  on busy pictures, and the big short-video look. Each sets the sizes for horizontal and vertical
  video and how many Chinese characters a line holds there, so a vertical line never wraps into
  three; anything finer is the Kdenlive project or the user's own template.
- **Chinese-only subtitles of a talk in another language follow the translation's sentences.** A
  translation is made per sentence and then split over the spoken lines in proportion to their
  length, which suits bilingual subtitles (each Chinese line under its English one) but cut Chinese
  mid-phrase ("我打电话给特拉维斯 / 县的书记员"). `<name>.zh.srt` (and burned Chinese-only
  subtitles) now take each sentence whole, break it at its own punctuation and words, and share
  the sentence's time span between the lines.
- **A line that grows too long ends between words**: after punctuation or at the longest pause,
  never inside a jieba word, and not on a word that leans on the next (是, 的, 就 …). Whisper gives
  Chinese one character at a time, often with no pause between, so a plain length limit split 经|济.

## Render (FFmpeg)

- **Audio is built in Python** (`render.build_audio`): the keep ranges are joined at 48 kHz, where
  one video frame is exactly 48000/fps samples, with a fade at every join; FFmpeg cuts the video
  with `select` on the same grid.
- **An ffmpeg with libass is preferred.** Homebrew's ffmpeg 8+ has no libass, so subtitles could
  not be burned in; imageio-ffmpeg's bundled build has libass and VideoToolbox.
- **`--speed`** scales the whole edit after the frame-exact cut (video `setpts`, audio `atempo`,
  pitch kept); subtitle and
  card times are divided by the speed.

- **HDR is tone-mapped to SDR, not passed through.** Platforms and players handle HLG and Dolby
  Vision unevenly, and a 10-bit HLG frame written as 8-bit without conversion looks grey. zscale to
  linear light, `tonemap=hable` with no desaturation, then BT.709, tagged bt709 on the stream.
- **Loudness: -14 LUFS for short videos, the source's own level otherwise.** Short-video feeds play
  near -14; a long-form episode is often listened to on its own, and normalising it would change a
  mix someone may have set on purpose. Two-pass loudnorm with a -1.5 dBTP ceiling; the report says
  when loudnorm had to compress instead of applying one gain.
- **A rotated phone recording is reported at its displayed size.** ffmpeg's filters turn the frames
  upright, so everything downstream (subtitle layout, inserts, the size check) uses the displayed
  size, and a rotation tag left on an output is a check failure.

- **An MP4 is never overwritten.** A second run writes `_edited_2.mp4`: the first may already be
  reviewed or uploaded. `job.json` records the arguments (as typed, with the folder they were typed
  in) and the input files' sizes and dates, so `jianjian rerun` repeats a run exactly. On the test
  excerpt a rerun gave the same 926 decoded frames and the same audio as the first run.

## Validation

- **Sync probes compare against sample-exact expected audio.** Rounding each keep range to 16 kHz
  on its own (533.33 samples per frame) drifted a few samples per cut and caused false failures.
- **Sped-up renders are compared by loudness envelope.** atempo chooses its overlap chunks
  differently at 48 kHz and 16 kHz, so waveforms differ (correlation ~0.3) although the audio is
  aligned (envelope correlation ~0.98, 0–10 ms offset; a 1.5-s misalignment scores −0.7).
- **Subtitle timing** was checked by re-transcribing the output: subtitle starts vs first spoken
  word, median within a few ms and no drift, at 1.0× and 1.05×.

## Models and licenses

- Translation uses Qwen2.5-7B-Instruct (Apache-2.0) on Macs with 16 GB+ RAM and
  Qwen2.5-1.5B-Instruct (Apache-2.0) below that. Qwen2.5-3B was dropped: it uses the
  "qwen-research" license, not an open-source one.
