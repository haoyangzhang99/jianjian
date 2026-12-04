# jianjian 剪剪

**Edit a talk, podcast or video-call recording on your Mac, locally and for free.** Long pauses
and filler words are trimmed, synchronized Chinese + English subtitles are added, and you get a
finished MP4 — plus, if you want to adjust the edit by hand, a project for
[Kdenlive](https://kdenlive.org) (open source).

- **Pause trimming** with presets for Shorts, YouTube, conversations, podcasts and interviews
- **Filler-word removal** (optional): uh / um and stutters automatically; "like / you know" after review
- **Bilingual subtitles**, transcribed and translated on your Mac (Whisper + Qwen2.5 via MLX)
- **An MP4** with burned-in subtitles, rendered by FFmpeg, and on request (`--project kdenlive`)
  **a new, editable Kdenlive project** that references your original file
- **Optional speed-up** (e.g. 1.05×) with the voice pitch kept
- **Cold open** (optional): start a short video on a hook line from later in the recording
- **Built for coding agents** (Claude Code, Codex): a skill maps plain-language requests to the tool

No paid software, no API keys, and no media leaves the Mac. The network is used once, at setup, to
download open-source packages and models. The one exception is the optional `--animations`: it
fetches HyperFrames and a headless Chrome the first time it runs, and the starter animation page
loads GSAP from a CDN on each render (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

> jianjian is an independent project, not affiliated with or endorsed by KDE. Tested with
> Kdenlive 25.12.2 on macOS. Want music or stickers? Drop the MP4 into any editor you like.

## Requirements

- An Apple Silicon Mac (MLX translation needs it)
- An arm64 Python 3.10–3.13, or [`uv`](https://github.com/astral-sh/uv)
- About 12 GB of free disk for packages and models
- [Kdenlive](https://kdenlive.org) only if you want a project to adjust (`--project kdenlive`; the
  MP4 doesn't need it). On macOS 27, use
  [Kdenlive 25.12.2](https://download.kde.org/Attic/kdenlive/25.12/macOS/): 26.04 and later crash
  at startup there (see Pitfalls). Elsewhere `brew install --cask kdenlive` is fine.
- Node.js 22+ for explainer animations (optional: only `--animations` needs it; `brew install node`)

## Install

```bash
git clone https://github.com/haoyangzhang99/jianjian.git
cd jianjian
bash setup.sh
```

Setup:

- Creates `./.venv` with faster-whisper, mlx-lm, opencc, jieba and imageio-ffmpeg. Nothing is
  installed system-wide.
- Downloads the Whisper large-v3-turbo model (about 1.6 GB) into `~/.cache/huggingface`.
- Downloads a translation model into the same cache, sized to your RAM:
  - 16 GB or more: Qwen2.5-7B-Instruct, 4-bit, about 4.3 GB
  - less than 16 GB: Qwen2.5-1.5B-Instruct, 4-bit, about 0.9 GB (lower translation quality)
- Links the `jianjian` command into `~/.local/bin`.
- Links `skill/` into `~/.agents/skills`, `~/.codex/skills` and `~/.claude/skills`, for whichever
  of those already exist, so coding agents can use it from plain language.

No macOS permissions are needed. jianjian reads your video and writes only into a new
`<name>_edit/` output folder next to it. It never overwrites an MP4 or a project; it only adds new
ones.

## Quick start

With a coding agent, the agent runs these for you (see below). By hand:

```bash
jianjian intake ~/Videos/episode.mp4               # facts + the questions still open (JSON)
jianjian brief ~/Videos/episode.mp4 --answers answers.json   # settings + a confirmation sheet
jianjian brief --confirm ~/Videos/episode_edit     # after you've read the sheet
jianjian edit ~/Videos/episode.mp4                 # takes its settings from the confirmed brief
jianjian edit ~/Videos/episode.mp4 --preset conversation --cut-fillers --speed 1.05   # or set them yourself
jianjian doctor                                    # check the environment
```

`answers.json` holds the option ids intake offered, e.g.
`{"type": "episode", "platforms": "long", "clean": "fillers", "subtitles": "bi"}`. A planning tool
can leave a `brief_answers.json` next to the video (or in a `working/` folder beside it) with the
answers it already knows (`platforms` as a list of names, `subtitles` like `"zh+en"`, `speed`,
`script`); those questions are then not asked.

Or ask your coding agent in plain language:

> Edit ~/Videos/episode.mp4: trim the pauses, cut filler words, add Chinese and English
> subtitles, and export it.

The agent asks at most four plain questions (what kind of video, where it goes, how clean, which
subtitles), each with a recommended answer, then shows a confirmation sheet — what it will do, what
it won't, what you need to do, roughly how long — and starts only after you say yes (see
`skill/SKILL.md` §0). You get an MP4, and a Kdenlive project too if you ask for one. For Douyin,
Xiaohongshu or Shorts it also proposes a 3 / 15 / 30 s opening (hook, value, structure) and trims
the preamble so the edit opens on the hook, or moves a later hook line to the front with `--hook`.

Output goes to `<video folder>/<name>_edit/`:

| File | What |
|---|---|
| `report.md` / `report.json` | What was done, the validation and sync checks, and the places to listen to first |
| `<name>_edited.mp4` | Finished video with burned-in subtitles. An earlier MP4 is never overwritten: the next run writes `_edited_2.mp4`, then `_3` … (`report.md` names the one it made) |
| `job.json` | The run's arguments and input files; `jianjian rerun <folder>` repeats it |
| `brief.json` | The answers, the settings they lead to, the stops for review, the confirmation sheet (from `jianjian brief`) |
| `<name>.zh.srt`, `.en.srt`, `.bilingual.srt`, `.bilingual.ass` | Subtitles on the edited timeline |
| `<name>.original-timeline.srt` | Subtitles on the original, uncut timeline |
| `cues.json` | Every subtitle line with its translation; edit it and rerun with `--cues` |
| `fillers.json`, `fillers_review.md` | Filler-word candidates and decisions (with `--cut-fillers`) |
| `cuts.json` | The exact keep ranges and removed pauses / fillers |
| `<project>.kdenlive`, `<project>.kdenlive.ass` | With `--project kdenlive`: the Kdenlive project and its subtitle track (keep them together) |

Open the `.kdenlive` file in Kdenlive (File → Open). The timeline has the sound of each kept range
on A1 and its picture on V1 (grouped, so they move together), explainer animations on V2, and the
subtitles (with cards on a second layer) on Kdenlive's subtitle track. Export from Kdenlive with
Render, or use jianjian's MP4.

## Pause presets

| Preset | Pauses longer than | become | Best for |
|---|---|---|---|
| `shorts` | 0.5 s | 0.25 s | Shorts / Reels / TikTok, one speaker, fastest pace |
| `youtube` | 0.6 s | 0.3 s | YouTube talking head, one speaker |
| `conversation` | 0.6 s | 0.35 s | YouTube conversation, 2+ speakers (keeps turn-taking natural) |
| `podcast` | 0.75 s | 0.4 s | Podcast / long-form listening, relaxed pace |
| `interview` | 1.0 s | 0.6 s | Slow, reflective interview; keeps thinking pauses |

Pauses at or below the threshold are left as they are; longer ones are shortened to the kept
length. The values follow common silence-removal tools: Mubert Cast's default is pauses over 0.5 s
shortened to 0.3 s, FireCut suggests 750 ms with 250 + 250 ms padding, AutoCut calls 0.3–0.5 s
ideal for YouTube, auto-editor keeps 0.2 s each side, and Chinese 口播 guidance keeps 0.2–0.8 s
(0.8–1.2 s for interviews).

## Settings

| Flag | Default | Meaning |
|---|---|---|
| `--preset NAME` | **required** | Pause handling; see the presets above. There is no default because the right pace depends on the video. |
| `--max-pause S --keep-pause S` | | Exact pause thresholds instead of a preset |
| `--no-cut` | | Keep the full length (subtitles only) |
| `--cut-fillers` | | Also cut uh/um and stutter repeats (also "they, uh, they"). like / so / you know, word restarts and **content-cut suggestions** (preamble, logistics, word searches, back-and-forth, restarts, an unfinished ending) are listed in `fillers_review.md` for review, not cut. `report.md` also lists **B-roll insert points** ("put the clip here"). |
| `--fillers FILE` | | Apply a reviewed `fillers.json` (`"cut": true/false` per candidate; restarts can be added by word range) |
| `--hook START-END` | | Cold open: play this span of the original (seconds or m:ss, e.g. `10:16.3-10:24.4`) first, then the edit from the start. Repeat for several spans. |
| `--hook-mode teaser\|move` | teaser | `teaser`: the hook also plays again at its original place; `move`: only at the start |
| `--insert AT=CLIP` | | Put a clip (a film scene, a screen recording) into the edit at this moment of the original (seconds or m:ss; a moment inside a cut snaps to the cut). It plays at normal speed even with `--speed`, with its own sound matched to the conversation's loudness, scaled to fit the frame. Repeat for several clips. Use the B-roll insert points in `report.md`. |
| `--speed 1.05` | 1.0 | Play the whole edit faster, voice pitch kept. 1.05× is barely noticeable, 1.1× feels brisk, and above about 1.15× speech sounds rushed. |
| `--lang auto\|zh\|en` | auto | `auto` detects the language per segment, which suits mixed Chinese/English speakers |
| `--subs bi\|zh\|en\|none` | bi | Which subtitle languages to create |
| `--glossary FILE` | | Term list for the translator, as `源词 = target` lines or JSON |
| `--cues FILE` | | Use a reviewed `cues.json` (fixed text and translations) |
| `--translations FILE` | | Import fixed or better translations (`{"id": "text"}`) |
| `--cards FILE` | | Explainer cards: `[{"at": src_seconds, "duration": 6, "title": "", "text": ""}]` |
| `--animations FILE` | | Explainer animations over the talk: `[{"html": "page.html", "from": src_seconds, "to": src_seconds, "beats": {"name": src_seconds}, "data": {}}]`. Each page is a [HyperFrames](https://github.com/heygen-com/hyperframes) composition (needs Node.js 22+), rendered to a transparent clip on its own track; see skill/SKILL.md §5b and the starter `skill/animations/steps.html`. |
| `--project none\|kdenlive` | none | Also write a Kdenlive project to adjust the edit by hand |
| `--project-name NAME` | `<name>_auto_<date>` | Name of the Kdenlive project |
| `--no-render` | | Skip the MP4 (e.g. only subtitles, or only the project) |
| `--no-burn` / `--soft-subs` | | Don't burn in subtitles / also add selectable subtitle tracks |
| `--fps 30` | 30 | Timeline frame rate; every cut is snapped to this frame grid |

Re-runs are fast: the VAD and transcripts are cached in `work/`, so changing pause settings,
subtitles, fillers or cards doesn't re-transcribe. The cache records the source file's size and
date: a different file saved under the same name is analysed again. Use `--redo-asr` to force a
fresh transcript.

To fix a word the transcript got wrong (a word's end too early, a word it missed), don't edit
`work/transcript.json`: write the fix to `work/transcript.patch.json`. It is applied after every
transcription, `--redo-asr` included, and `report.md` lists any fix that no longer finds its word:

```json
[
  {"at": 83.42, "word": "Gallery", "set": {"e": 84.1}},
  {"at": 90.0, "word": "um", "delete": true, "which": "transcript"},
  {"insert": {"w": "so", "s": 91.2, "e": 91.5}, "which": "verbatim"}
]
```

A word is found by its start time (within 0.3 s of `at`) and its text; `which` is `transcript`,
`verbatim` or `both` (default). The speech recogniser's own output stays in `work/*.raw.json`.

`jianjian rerun <output folder>` runs an edit again with the arguments recorded in its `job.json`,
from the same folder; it says if an input file changed since. With unchanged inputs the new MP4
has the same frames and sound as the first.

## Review before publishing

Automatic subtitles are well timed but not publish-ready: expect wrong proper names (titles,
people, brands), a few mishearings and roughly one mistranslated line in ten. The workflow, which
an agent can do for you (see `skill/SKILL.md`):

1. Review `cues.json`: fix `text` and `translation` in a copy, rerun with `--cues reviewed.json`.
2. With `--cut-fillers`: review `fillers_review.md`, set `"cut"` in `fillers.json` (fillers and
   the suggested content cuts), rerun with `--fillers fillers.json`. Optionally run `.venv/bin/python tools/verify_words.py <out>` to confirm
   no real words were cut.
3. Watch the result, starting with the places under **"Listen to these first"** at the end of
   `report.md`: content cuts, cut edges still in sound, the joins around inserted clips and the
   cold open, plus what the automatic checks found (a word a pause cut took out, a scrap under
   0.8 s next to a content cut, speech without a subtitle). Times are in the exported video.

**Your editing style.** After you accept a video, the agent offers to note the choices you made
(pace, what you cut, subtitle style, how you like to review) in `editing-style.local.md` in this
folder, and reads it before the next video. The file is git-ignored: it stays on your machine and
is never committed. Delete it to start over.

## Clips for short-video platforms

A finished episode can be cut into a series of parts or into highlights for Douyin, TikTok, Reels
or Shorts:

```bash
jianjian clips episode.mp4 --prefix ep01_ "big-question=12:03.5-13:10" "story=4:10-4:31.5,4:41-5:20"
```

Each clip is one or more spans of the video (times in seconds or `[h:]m:ss`; several spans are
joined, to drop a line in the middle). Every edge moves to the quietest frame within 0.25 s
(`--snap`), clips are re-encoded so they start exactly there, each gets a 15/30-ms fade, and
`plan.json` lists where every clip came from. `--from clips.json` reads a list instead.

Choosing the moments is the editorial part: [docs/HIGHLIGHTS.md](docs/HIGHLIGHTS.md) collects what
research, clipping tools and real podcast channels show about which moments work as short clips,
as a five-point checklist. An agent following `skill/SKILL.md` reads the transcript, proposes
candidates with scores and cuts the ones you approve.

## How it works

```
video ─► 16 kHz audio ─► Silero VAD ─┐
                    └─► faster-whisper (word timestamps) ─┤ (+ verbatim pass for filler words)
                                                          ├─► keep ranges, snapped to 1/fps
                                                          │      │
             subtitle cues ◄─ word grouping ◄─────────────┘      ├─► Kdenlive project (on request)
                │                                                │      clips = keep ranges of the ORIGINAL file
          MLX translation (Qwen2.5)                              │      subtitles = bilingual cues on the edit
                │                                                └─► FFmpeg render (same keep ranges)
                └──────────────── remapped onto edited timeline ─────────► SRT / ASS / burned-in MP4
```

- **Sync.** The Kdenlive timeline, the render and the subtitles all use the same frame-snapped keep
  ranges, so the edit can't drift over hundreds of cuts. Each render is checked automatically by
  cross-correlating its audio with the expected audio.
- **Fillers** come from a second, verbatim Whisper pass and are re-located on the waveform, because
  Whisper's timestamps for "uh" are often 0.1–0.5 s off. Cuts never reach into neighbouring words
  and get a short audio fade.
- **Translation** works one whole sentence at a time, then splits each translation back over that
  sentence's subtitle lines at word boundaries.
- **Projects.** jianjian never edits an existing project (it may hold your own edits) or overwrites
  an MP4; it writes new ones.

[docs/DECISIONS.md](docs/DECISIONS.md) explains each design choice and the test result behind it.

## Capability report

Tested on an Apple Silicon Mac (48 GB RAM) with a 15-minute, two-speaker English
conversation recorded on a video call. A full run (transcribe, translate, render) took about
4.5 minutes; expect roughly 15–20 minutes for a 60-minute episode.

**Fully automated and tested**

| Feature | Result on the test recording |
|---|---|
| Pause trimming | `conversation` preset: 15:00 → 12:20 together with filler cuts. Cuts snapped to the 1/30 s grid, never inside a word. |
| Filler words | 234 candidates; 117 uh/um and 28 stutter repeats cut automatically. Re-transcribing the edit: 0 real words cut, 13 of 118 uh/um still audible (mostly glued to a word). |
| Transcription | faster-whisper large-v3-turbo on the CPU, about 10× realtime, punctuated throughout |
| Bilingual subtitles | 258 lines, burned into the MP4 |
| Translation | Qwen2.5-7B via MLX, en → zh, about 0.4 s per sentence, 0 failed lines |
| MP4 export | 1080p, 30 fps, VideoToolbox; duration exact, A/V sync within 10 ms at every probe (also at 1.05×) |
| Speed-up | 1.05×: subtitle starts vs spoken words median −3 ms, no drift |
| Cold open (`--hook`) | A line from 10:16 played first, as a teaser and moved (also with two hooks): the MP4 opens on it, its subtitles start at 0.07 s on the spoken word, all sync probes within 10 ms (also at 1.05×) |
| Validation | `report.md` lists each check; the command exits with code 2 if one fails |

**Partially automated**

- **Subtitle quality** needs the review pass above. On the test recording the review fixed 15
  transcript lines (names, a few mishearings) and about 30 real translation errors.
- **Contextual fillers** (like / so / you know / restarts) are listed for review: 36 of 84 were cut.
  The review also kept "repeats" that were really two speakers echoing each other.
- **Explainer cards** (`--cards`) are built but not yet tested on a real episode.
- **Kdenlive project** (`--project kdenlive`) is not yet tested on a real episode. On a
  20-s test video with four cuts, an inserted clip, a transparent animation, bilingual subtitles and
  a card: Kdenlive 25.12.2 opens it with every clip in place, and MLT (`melt`, Kdenlive's renderer)
  plays it with the sound 0 ms off at every probe. A real 32-s interview clip (no cuts, reviewed
  bilingual subtitles) opens in Kdenlive 25.12.2 with both
  subtitle lines and their styles; its melt render shows the same picture and subtitles as
  jianjian's MP4, with the sound 0 ms off at every probe. With `--speed` the clips play faster
  without keeping the pitch (Pitfalls → Kdenlive).
- **Explainer animations** (`--animations`, prototype): the agent picks the moments and writes the
  pages; jianjian times them to the words, renders them with HyperFrames and overlays them. On the
  test recording: two 30-s animations rendered in about 12 s each, every step appeared on its word
  after cuts and 1.05×, and the MP4's sync probes stayed within 10 ms.
- **Chinese and mixed zh/en audio:** the code paths exist but are not yet tested on real audio.
- **Scripted solo talks with retakes** (`tools/words_by_pause.py`, `tools/marking.py`,
  `tools/assemble_takes.py`; skill §4b): the speaker marks a transcript, and the tools drop the
  deleted takes and swap in re-recorded sentences before the pause cut. Used on one 25-minute
  English talk (39 lines deleted, 4 sentences re-recorded, 14.5 min at 1.2×); the agent still
  flags the lines and checks the result word by word.

**Manual**

- Exporting from inside Kdenlive (Render); jianjian's MP4 is the automated export.
- Edits made by hand in Kdenlive. To change something automated, rerun jianjian; it writes a new
  project.
- Listening to the cuts before publishing.

**Unsupported**

- Jianying (剪映) drafts: removed in 2026-12 (see Pitfalls → History). Drop the MP4 into Jianying
  if you want its music, stickers or effects.
- Speaker labels (diarization).

## Pitfalls

Every mistake found while building and using jianjian is written down here: what went wrong, why,
and what to do. [docs/DECISIONS.md](docs/DECISIONS.md) has the longer story behind each design
choice. **Add new pitfalls here as you find them.**

**Kdenlive**

- **Kdenlive 26.04 and later crash at startup on macOS 27** (26.04.3 and 26.08.2 tested, with or
  without a project): Qt 6.11 crashes in its mouse-cursor code (`QGuiApplication::setOverrideCursor`
  → `QImage::toCGImage`) while Kdenlive builds its file browser. Kdenlive 25.12.2 (Qt 6.10) works.
  `jianjian doctor` warns about it.
- **`kdenlive --render` crashes on any project with subtitles,** because loading a subtitle track
  calls the main window, which `--render` mode doesn't create. Render with `melt` instead (inside
  `Kdenlive.app/Contents/MacOS/`), which is also what the tests use.
- **Keeping the pitch in MLT delays the sound.** A timewarp clip with `warp_pitch=1` goes through
  Rubber Band, whose ~110 ms latency MLT reports but doesn't compensate, so a 1.05× project played
  3 frames out of sync. jianjian writes sped-up clips without pitch keeping (voices about 0.8
  semitone higher at 1.05×); its own MP4 keeps the pitch.
- **A Kdenlive audio fade-in silences the clip's whole first frame:** MLT applies a volume filter
  per frame. Fade only the end of each clip (the last frame ramps down).
- **Kdenlive reads subtitles from `<project>.kdenlive.ass` next to the project,** not from the
  filter's `av.filename`; keep the two files together when moving a project.
- **After a force-quit, Kdenlive offers "Reset Configuration" on its next start.** Kdenlive ignores
  a normal quit while a dialog (e.g. "save changes?") is open, so it was force-quit, and the next
  launch said it had crashed. Choose Start Normally; resetting only throws away your settings.
  Kdenlive also snaps subtitle times to its frame grid when it loads them (moves of up to one frame).
- **Steady test noise can't check sped-up sync:** pink noise has a flat loudness envelope, so the
  envelope comparison found nothing to align and reported a false mismatch. Use bursts.

**Transcription**

- **`initial_prompt` only reaches the first 30-s window** (with `condition_on_previous_text=False`);
  after that, transcripts lost punctuation. Send the style prompt as `hotwords`.
- **Names or term lists in the prompt leak into the transcript** and can start a repetition loop
  that swallows real speech. Fix names during review instead.
- **PyAV 19 breaks faster-whisper 1.2.1** (`metadata_errors=` was removed). Keep `av<17`.
- **Whisper drops "uh/um" and mistimes the ones it keeps** (often 0.1–0.5 s off). Use a verbatim
  pass to find fillers and locate each one on the waveform before cutting.
- **Re-transcriptions misspell names** (e.g. a surname heard as a different word). Never match
  lines between two transcriptions by exact words; match by position and fuzzy similarity.
- **A whole-file pass dropped retakes and whole sentences after long pauses.** On a 25-minute
  scripted talk the transcript showed one word stretched over 5–9 s where the speaker had stopped
  and read the sentence again (10 places), and later left out about 30 s of ordinary sentences. The
  speaker marks the takes to delete from that transcript, so a missing take ends up in the video.
  Transcribe each stretch of speech on its own (`tools/words_by_pause.py`) before making a
  transcript for marking, and again to check a cut word by word. Chunked passes make more
  single-word errors (less context), so use them for coverage, not for spelling.
- **The whole-file transcript dropped whole sentences again.** On a 6-minute assembled talk,
  faster-whisper skipped about 18 s (two full sentences) and the subtitles stopped there;
  transcribing chunk by chunk between pauses didn't. After transcription jianjian now looks for
  stretches with no word where the speech detector heard at least 3 s of speech (summed over its
  regions, since it splits a sentence at every breath), warns, and transcribes each on its own. On a
  real 40-s excerpt it found and refilled both a simulated 11-s drop and a 4-s drop the whole-file
  pass had made at the start.
- **A new recording under an old name got the old transcript.** The cache in `work/` was trusted by
  file name only, so re-exporting a recording (or saving another take as `talk.mov`) into the same
  output folder kept the old words and cut the new video by them. The cache now records the source
  file's size and date and is redone when they differ.
- **`--redo-asr` threw away hand fixes.** Word-end fixes were made by editing
  `work/transcript.json`, and a fresh transcription overwrote them. Write them to
  `work/transcript.patch.json` instead; it is applied after every transcription.

**Cutting**

- **Cuts placed from word times around a retake left half a word in, or took a wanted word out.**
  Near a retake Whisper's word times were up to a second off ("forget" timed a second before it
  was said; "thousand" inside the span to delete). Place those cuts on the level envelope: the
  silence after the last wanted word and the onset of the next (`tools/assemble_takes.py`), then
  transcribe the result and compare it with the text that should remain.
- **A soft "s" reads as silence.** Cutting one extra word between two "dips" also removed the word
  before it, because the first dip was the s of "see", not a gap. After a single-word cut,
  transcribe that sentence on its own; if a word is glued to its neighbours, leave it in.

- **Cuts landed inside audible sound.** The speech detector misses soft sounds (trailing
  syllables, breaths, short interjections), and a filler cut can nick the neighbouring word, so
  words sounded cut off. Now every cut edge is checked against the audio and moved to a quiet point
  (`jianjian/edges.py`); `report.md` lists how many edges still sit in sound. Listen to those.
- **Only the side that stays has to be quiet.** Requiring quiet on both sides of a cut edge dropped
  most filler cuts, because the removed side is the "uh" itself. Check the kept audio next to the
  edge.
- **Video-call recordings contain digital silence.** Call apps mute the line between words (exact
  zeros, about 5% of one test recording). A noise floor estimated with those frames sat at -120 dB,
  so every ordinary pause looked loud. Ignore digital silence, and compare against the speech level
  as well as the room tone.
- **Fillers glued to words have no quiet point,** only a narrow valley (often under 40 ms). Measure
  loudness at the exact cut frame, not the loudest frame nearby, or the valley is never found.
  Leaving glued fillers in was tried and rejected in a listening test (the stutters bothered more
  than the valley cuts, which didn't sound clipped), so they are cut at the valley.
- **A filler cut's edges must stay near the filler, and only move inward.** Letting them slide
  anywhere inside the cut found a quiet point *before* the filler (so it wasn't cut at all) or the
  dip *inside* a stutter like "have you" (so half of it stayed); letting them move 70 ms *outward*
  clipped the end of the neighbouring word ("because" -> "becau-"). Search only within 70 ms
  inside each boundary.
- **"30 dB below the speech" is not quiet.** A soft tail after a word (a fading syllable or a
  breath) 35-40 dB below the speech is still heard when a cut stops it abruptly, and a listener
  heard it as the word being cut off. Pause cuts now start and end only where the audio is 45 dB
  below the speech.
- **Metrics are not the ear.** "Cut edges in audible sound" dropped by a third, yet in a listening
  test the moved edges didn't sound better; the change that mattered was cutting the stutters. Let
  the listener decide between versions, and judge filler removal by the share of the filler's
  sound that is cut, not its time span.
- **Checking "no word was cut" by word midpoints misses clipped word edges.** Check the audio
  level at each cut edge too, and treat transcript timings for short words ("I", "and") with
  caution: they are often 50 ms off, so a word-edge overlap test flags cuts that are fine.
- **A broken measurement overstates the problem.** The first count of "cuts in audible sound"
  (200 of 227) used the digital-silence noise floor above; the corrected count was 153. Re-check a
  metric whenever its definition changes.
- **A hard pause threshold is uneven:** a pause just under the threshold stays longer than a long
  pause that was shortened. Use a preset that fits the content, or exact values.
- **`--no-cut` reported "removed 1 pauses/fillers, 0.016s" and a "custom" preset.** Keep ranges
  end on the frame grid, so the source's last partial frame (a few ms) is never used, and the
  stats counted that sliver as a cut. Measure removed time against the frame-grid end, not the raw
  duration, and report `--no-cut` as "no cuts" instead of falling back to the default pause values.

- **Repeated words are not always a restart.** A restart detector that looked for a phrase said
  twice within a few words also flagged plain repetition (sentences shaped like "it starts *at the*
  station and ends *at the* airport") and lists (shaped like "a red shirt or a red hat"). Require
  a break (comma, "...", dash or uh) in the abandoned part and no sentence end, and keep restarts
  as suggestions for review.
- **A word said twice across a sentence end is not a stutter.** The stutter detector cut "what do
  you call *this*? This is art" and "that's what it's *for*. For real" (the second speaker
  starts a new sentence with the same word), and a rule cutting a sentence-final "so" also took "I
  don't think *so*." Only cut a repeat when the first copy doesn't end a sentence, and review
  sentence-final discourse words one by one. The subtitle tidier had the same blind spot: it
  merged "for. For real" into "for. real" as if it were "the the".
- **Meta words occur in normal content.** Matching "recording" or "delete this part" flagged
  ordinary sentences and a joke about deleting a take. Match only unmistakable talk about the call
  ("is it recording", "can you hear me", "you're muted").
- **A restart cut can flip the meaning.** Cutting from the first copy of a phrase to the second
  turned a sentence shaped like "the report says, it's not, it *doesn't* say X"
  into "the report says X". It also drops list items ("if it rains, if it snows") and the
  subject of a quote ("she says, uh, you know, I quit…"). Review a restart by reading the
  sentence that is *left*, not the part that is removed; on a 90-minute test episode about a
  quarter of the suggested restarts had to be kept.
- **Two content cuts that touched left the speech between them in.** The verbatim transcript skipped
  4 s ("Okay, go ahead. If you're new here") between the end of one approved cut
  and the start of the next, so that stretch had no words to cut and stayed in the edit. Join
  content cuts that have no kept word between them into one span.
- **A request for B-roll can be missing from one transcript.** The clean transcript dropped a
  request to show a clip (the verbatim one had it) and misheard "clip" as "cliff" elsewhere.
  Look for insert points in every transcript there is, and match the request ("we could play it"),
  not only the noun.
- **Mapping a moment inside a cut to the edit assumed the edit was one stretch of the recording.**
  With inserted clips it is several, so a B-roll request inside a cut was reported 20 minutes late
  (after the last clip) instead of where its clip plays. Map such a moment to the stretch that
  starts before it.

**Subtitles and translation**

- **Translating several lines per request let the model shift text into the neighbouring line.**
  Translate one sentence at a time and split it back over its lines.
- **Subtitle text must follow the final edit, not an earlier one.** When someone edits the video
  further (e.g. in another editor), rebuild each line's text from the edited video's own audio. Patching
  the old text fails: a stutter copy that is already shown once gets deleted again, and a cut that
  spans several lines is missed.
- **Placing old subtitle lines on a new edit by matching words leaves gaps** when words are
  misheard. Give every spoken word to exactly one line and close any gap by position.
- **Stretching a subtitle over a leftover word without changing its text** shows text that
  doesn't match the speech. Put the word into the line's text, or move the line boundary.
- **A transcript can silently skip a sentence.** Transcribing a whole long file once heard a full
  sentence as "Mm-hmm", so the sentence looked cut and its subtitle was dropped, and the coverage
  check (built on the same transcript) missed it too. Never treat "not in the transcript" as "cut"
  without checking the audio, and check subtitle coverage against the audio itself (speech
  detection), not against the transcript the subtitles came from.
- **An English passage inside a mostly Chinese talk can vanish from the transcript.** With
  `--lang auto`, every sampled window was Chinese, so the whole file got the Chinese prompt and a
  28-s English quote came out as nothing (one line of it survived). Look for long speech gaps in
  `original-timeline.srt`; transcribing just that span with `language="en"` recovered it. The
  verbatim transcript did worse on the same span: it looped one Chinese phrase ~25 times. Replace
  the span's words in both `work/transcript*.json` before writing restart cuts against them.
- **A restart cut can leave the last word's tail in.** Whisper ends a word 0.1–0.5 s early when a
  pause follows, so the tail stayed between the cut and the next pause: 3 of 5 restart cuts in one
  short video, one heard as a different word. A transcript of the edit misses tails this short.
  Look for short keep ranges (< 0.8 s) right after a content cut in `cuts.json`, measure the
  loudness there, and extend the word's end in `work/transcript*.json` to where the sound stops.
- **A restart cut did not always leave the subtitles.** Where the clean and verbatim transcripts
  word a passage differently ("可能也" vs "可能也被，呃也"), the cut text stayed in the line, and a
  0.4-s leftover keep showed a whole cut line for a moment. Read the edited `.srt` after content
  cuts and fix lines with `--cues`.
- **Removing a cut word from a subtitle removed a word that is still spoken.** Subtitle text comes
  from the clean transcript, which often already leaves a restart out ("it took a, maybe a
  whole week" is written "it took maybe a whole week"); stripping the cut "a" again took the real
  one ("it took maybe whole week"). Only strip a word when the line shows it more often than the edited
  audio still says it.
- **Saved translations were looked up by each line's text before filler words were removed,** but
  saved with the text after, so about 40% of the lines were translated again on every run (2+
  minutes, and the wording changed between runs). Match saved translations after that step.
- **Subtitles leave out "uh/um", stutters and filler "you know / like / so"** on purpose. Keep the
  meaningful uses ("I like this", "fruit like apples").
- **Vertical subtitles were sized by the long side.** Sizes scaled with the height, so a 1080x1920
  video got type 1.8 times as big as a 1920x1080 one and only 8 Chinese characters fit a line.
  They now scale with the short side; on a vertical video the lines sit at chest height (bottom
  edge near y 1540) with a wider right margin, clear of the caption and buttons that short-video
  apps draw over the lower part and the right edge. Landscape layout is unchanged.

**Render and checks**

- **Cropping a clip to fill the frame would cut off the film's own subtitles.** A screen recording of a
  film has the subtitles in the black bar under the picture. Inserted clips are scaled to fit and
  padded, never cropped.
- **An inserted clip split a keep range one frame before the cut began,** so 33 ms of the next word
  played right after the clip. Word times are only roughly right, so "the start of the word after"
  can sit a frame inside the kept audio. Snap an insert point within 0.3 s of a keep range's edge
  to that edge.
- **A subtitle that ends exactly where an inserted clip starts showed on the clip's first frame**
  (times on the sped-up timeline aren't on the frame grid). Keep subtitle lines a frame clear of
  inserted clips.

- **Stream-copying a new opening onto a finished video put its audio 41 ms late.** ffmpeg's concat
  demuxer kept each file's AAC start padding, and it also rewrote every keyframe. Join the video with
  `-f concat -auto_convert 0 -c copy`, after checking both files have the same SPS and PPS. Decode
  both audio tracks, join them and encode once, then measure the offset against the original.

- **Homebrew's ffmpeg 8+ has no libass,** so subtitles couldn't be burned in. Prefer an ffmpeg
  with libass (imageio-ffmpeg's build has it).
- **Rounding each cut to 16 kHz on its own drifts a few samples per cut** and caused false sync
  failures. Build the reference audio sample-exact.
- **Sped-up audio can't be compared by waveform** (atempo output differs between sample rates);
  compare loudness envelopes.

- **HyperFrames refused a render with an empty error.** Its strict mode (used so a broken page
  fails instead of rendering wrong) rejects a font named without `@font-face`, even a system font
  like PingFang SC, and `--quiet` also hid that message. Declare every font
  (`@font-face { font-family: "PingFang SC"; src: local("PingFang SC"); }`); jianjian no longer
  passes `--quiet` and shows the lint findings.
- **A rerun overwrote the animation clips an earlier project used.** A project points at files in
  the output folder, so re-rendering a changed page under the same name changed the older project
  too. Clips are now named by a hash of what was rendered; old ones stay until you delete them.
- **The default animation box covered a face.** On a side-by-side video call the top-right box sat
  on the second speaker. Look at a frame before choosing where an animation goes; the starter has
  a `band` layout for the empty strip above a call's picture.
- **`hyperframes snapshot` PNGs have no alpha,** so a still of a transparent overlay shows a flat
  background instead of the speaker, and a band can't be checked against the face. For previews,
  give the page a still of the video as its body background (preview copy only), then snapshot.
  Also pass `--describe false`: with `GEMINI_API_KEY` set, snapshot sends frames to Gemini.
- **A GSAP `fromTo` shows its start state from frame 0.** A click ripple built with `fromTo`
  (opacity 0.9 → 0) sat on screen for the whole animation before its click. Add
  `immediateRender: false` to any `fromTo` whose start state is visible.
- **Consecutive animations that draw one scene must end and start on the same picture.** Each
  animation is its own clip, so a full-screen UI split over several cues blinked at every join
  when each faded in and out. Rebuild the previous cue's end state at the start of the next, and
  fade only at the first and last cue of a run.
- **The default subtitles are too big and too low for a vertical talking head.** 96 px at 85 px
  from the bottom sits under the Douyin caption area; a 9:16 brief wanted 48–58 px in
  y 1450–1630. Burn your own `.ass` (`--no-burn`, then the libass ffmpeg jianjian finds:
  `jianjian.util.find_ffmpeg()`, as Homebrew's has neither libass nor drawtext), and place
  Chinese line breaks by hand where a length split would break a word (真/正, 坚/持).
- **A short-video solo talk went out at 1.0×.** The `shorts` preset only trims pauses; the 1.2×
  that short talks need was written only in one show's highlight rules, so nobody applied it and
  the video was posted at its recorded pace. Short-video solo talks now always get 1.2× overall
  (skill §0b): `--speed 1.2`, or speed up the final HyperFrames render with `setpts` + `atempo`.
- **The MP4 and the animations came out at 30 fps from a 60-fps recording.** `--fps` defaults to
  30 whatever the source is, and the animations render at the same rate. When a brief says "keep
  the source frame rate", pass `--fps 60` (ProRes clips double in size: ~2.4 GB for 3.5 min).
- **ffmpeg's `drawbox` doesn't write alpha:** a "transparent clip with a white box" made with it
  came out fully transparent, and a test of the overlay saw nothing. Use `geq` with an `a=`
  expression to build test clips with an alpha channel.
- **HyperFrames lint rejects moving a video with `left`/`top`/`width`.** Shrinking the talking head
  into a small window that way was flagged (layout animation is slow and not frame-exact). Animate
  `transform` (scale, x, y) and cut the window shape with `clip-path: inset(... round ...)`.
- **A HyperFrames project may hold only one root composition.** A template HTML with its own
  `data-composition-id`, kept next to the generated `index.html`, failed lint as a second root.
  Keep templates outside the folder you render.
- **Text swapped with `tl.set(el, {textContent})` doesn't survive seeking.** HyperFrames renders
  frames in parallel workers that seek out of order, so a caption or counter changed that way
  showed the wrong text. Give each caption line its own element and switch visibility.
- **HyperFrames lint rejects a `<video>` inside a timed wrapper** (a parent with `data-start`): the
  frame extractor and the visibility window disagree. Time the `<video>` itself and leave the
  wrapper that moves or crops it untimed.
- **A class name used twice shrank every chart to a thumbnail.** A full-page composition grows to
  many scenes in one stylesheet; a later `<svg class="chart">` picked up an earlier
  `.chart { width: 200px }`. Give each kind of block its own name and look at a still of every
  scene, not just the ones you changed.
- **A scene opened on an empty page for three seconds.** Its first element waited for a word said
  later. Every scene needs something on screen from its first frame.
- **Two tweens on the same property fought.** A card's entrance (opacity 0 → 0.4) was still running
  when its highlight (→ 1) started, and the card ended dim. Finish the entrance before the next
  change of the same property.
- **Measuring layout when the page loads gave zeros** for scenes that hadn't started. Lay things
  out in normal flow, and draw SVG strokes with `pathLength="1"` instead of `getTotalLength()`.
- **A serif CJK face had no glyph for "²".** The superscript just wasn't drawn. Write `<sup>2</sup>`.
- **`hyperframes snapshot` prints "Fonts FAILED" for fonts declared with `local()`** and still
  draws them correctly. Check the still, not the message.

- **A clip that drops a line kept that line's subtitle.** In a video with burned-in subtitles, the
  subtitle of the cut line was still on screen over the first frames of the next shot. When a
  clip skips a line, start the next span after its subtitle has gone, and look at the frames
  around the join.
- **Speakers don't always pause between sentences.** A topic boundary can fall between two words
  said without a gap ("…and it worked. And then…"); the quietest frame there is still 35 dB below
  speech at best. Cut at that dip, fade, and listen to it; `jianjian clips` flags such edges.
- **Two decodes of the same audio don't line up sample by sample.** A check correlating a clip's
  audio with the original reported -0.4 for perfect clips because the two decodes were 3 ms
  apart. Search for the best lag before calling audio mismatched.

- **A stretched word timestamp hides a pause.** Word spans protect words the speech detector
  missed, but Whisper often stretches a word over the silence next to it ("a" marked 0.9 s long), so
  that dead air counted as speech and was never shortened: 77 of 92 leftover pauses over 0.75 s in
  a 55-minute test. A word span over `long_word` (0.6 s) now protects only the detected speech
  inside it, plus `word_pad`; a long span with no detected speech stays whole, as it may be a quiet word.
- **A real clause can be cut as a filler.** A filler is re-located to the voiced burst between its
  neighbouring words. If the verbatim transcript missed a clause there ("that was a surprise
  *because nobody saw it coming*, um"), the burst is the clause, and the cut removes real speech
  that `verify_words.py` can't report, because it compares against the same transcript. Before the
  final render, look for clean-transcript words that fall inside a removed span and aren't
  in an approved cut, then set that filler to `"cut": false`.
- **Subtitles can outlive a content cut.** A line that only touches a kept range by a few frames
  stays in the SRT, showing words that are gone, and the clean transcript holds wording the
  verbatim one doesn't. Compare each surviving cue against the verbatim words left in the edit,
  and re-transcribe the audio where the two transcripts disagree.
- **Joining recordings from different apps needs more than a concat.** Call apps mix frame
  rates, sample rates, loudness (7 LU apart in one test) and colour range (full vs limited).
  Unconverted, the join can be tagged with one range for all of it, and `drawbox` black shows as
  grey 16 in a full-range frame. Convert every input to limited BT.709 before drawing, and match
  loudness per file. Keep the audio in the same `concat`: a video-only concat drops the padding
  where a video stream ends before its audio's segment, so the next file plays frames ahead of the
  sound. Compare frames across each join.
- **Keep ffmpeg filter strings out of zsh.** `$V[v0]` is an array subscript in zsh, so the variable
  and the label vanish, and the error ("Filter not found") doesn't say why. Put the command in a
  bash script or write `${V}"[v0]"`.
- **A phone recording was reported at its stored size, not the size it's shown at.** An iPhone held
  upright stores 3840x2160 frames plus a display matrix ("rotate 90°"). The probe read the stored
  size, so a vertical video was treated as landscape (subtitle sizes, inserts, checks), and a file
  built with stream copy or a concat could keep the tag while its frames were already upright, so
  players turned it on its side. The probe now reads the rotation from `ffmpeg -i` (PyAV doesn't give
  it) and reports the displayed size; `tools/assemble_takes.py` removes a leftover tag after
  encoding; the render check fails an MP4 that still has a rotation tag or isn't the source's
  displayed size.
- **iPhone HDR (HLG, Dolby Vision) came out grey or blown out.** The 10-bit BT.2020 HLG frames were
  encoded as 8-bit with no colour conversion, and players that don't read the HLG tag showed them
  washed out. The MP4, inserted clips and assembled takes now tone-map to BT.709 SDR
  (`zscale` → linear → `tonemap=hable` → BT.709, tagged bt709). This needs an ffmpeg with zscale
  (the bundled imageio-ffmpeg has it; Homebrew's ffmpeg 8+ doesn't); without it the log warns.
  `-color_trc` given as an output option isn't written by libx264 in ffmpeg 7: to make a test file
  tagged HLG, use `setparams=color_trc=arib-std-b67:...` in the filter chain.
- **A closing animation vanished a few frames before the video ended.** Its end frame was computed
  from the rounded edited length, a few frames short of what the render actually produced (with
  `--speed` more so), and the overlay let the video show through after the clip ran out. An
  animation whose `to` reaches the end of the video now holds its last frame
  (`overlay=eof_action=repeat`) to the real last frame.
- **Phone recordings are quiet.** A talk recorded on a phone measured -33 LUFS, far under
  the -14 that short-video feeds play at, so it sounded weak next to other videos. `--loudness`
  normalises the edit with two-pass loudnorm (true peak -1.5 dBTP; -14 by default with
  `--preset shorts`) and the report gives the MP4's loudness either way. loudnorm keeps one gain
  only when the peaks allow it; otherwise it falls back to dynamic mode (a compressor), and
  the report says so.
- **Three ffmpeg habits that cost time.** When grabbing a frame with burned subtitles, `-ss` before
  `-i` resets timestamps, so the subtitles don't show: add `-copyts`. `trim` followed by `tpad`
  doesn't make a video longer; limit the input with `-t` instead. `-shortest` together with `apad`
  cuts at the wrong place.
- **Moving the render's temporary files into `work/` broke burned-in subtitles.** ffmpeg runs with
  the MP4's folder as its working directory and names the `.ass` file relatively, which avoids
  escaping a full path inside the `subtitles` filter; run from `work/`, it couldn't find the file
  ("Unable to open talk.bilingual.ass"). `_render_filter.txt` stays next to the MP4.
- **A second run overwrote the MP4 someone had already reviewed.** Every run wrote
  `<name>_edited.mp4`. Now an existing MP4 is kept and the new one is `_edited_2.mp4`, `_3` …;
  `report.md` and `job.json` name the file each run made.

**Code**

- **An imported function shadowed by a local variable fails only on some runs.** `cmd_edit`
  imported `changed` and later assigned `changed, flag = …`; Python then treats `changed` as local
  in the whole function, so the first call raised `UnboundLocalError` — but only on the second run,
  when a cache existed and the condition stopped short-circuiting. Import such helpers under a
  distinct name (`file_changed`) in long functions.
- **A seeded cache was silently ignored.** `tools/vm_smoke.py` writes a placeholder transcript so
  the render can be tested without models; once the cache format gained fields (`prompt`, then the
  source check), its files no longer matched and edit transcribed for real instead. Seed the
  current format (`vad.json` with `source`, `transcript.raw.json`) and check the log says "reusing
  cache".
- **A command that prints JSON broke on its own progress lines.** `jianjian intake` prints JSON for
  the agent, but loading the audio for language detection logs a line to stdout first, so the
  output didn't parse. Commands whose stdout is data send progress to stderr
  (`contextlib.redirect_stdout(sys.stderr)` around the work).

**Before the edit (intake and brief)**

- **Merging the base of a stacked pull request with `--delete-branch` closed the PR on top.** The
  brief PR targeted the EditJob branch; deleting that branch on merge closed it instead of moving
  it to `main`, and a closed PR's base can't be changed. Retarget the upper PR to `main` *before*
  merging the lower one (or merge without deleting the branch), else open a new PR from the same
  branch.

- **A planning tool's platform list said "long-form" for a vertical Short.** Its list for a phone
  talk was `x, youtube, tiktok, instagram`; read literally, YouTube made it "both" and the brief
  would have planned a horizontal YouTube cut. A vertical video on YouTube is a Short: platform
  names are read together with the video's orientation.
- **Any text file next to the video looked like a script.** The first version offered every `.md`
  beside the recording (notes, a README) and recommended the transcript-marking flow for it. Only
  files named like a script (`script`, `稿`, `口播`, `台词`) count.
- **Paths in printed commands must survive the shell.** The commands `jianjian brief` prints first
  used JSON quoting, which turned `原片` into `\u539f\u7247` and isn't shell quoting anyway; they
  are now `shlex.quote`d absolute paths.

**History: Jianying drafts (removed 2026-12)**

jianjian used to write Jianying Pro (剪映专业版) drafts. They were removed: the format is
undocumented and encrypted once Jianying saves it, the library behind it could break with any
Jianying update, and the MP4 already covers what people used the draft for. What that work taught
still applies to any editor project:

- **Never update a draft in place; always add a new one.** Jianying encrypts `draft_info.json` only
  when it *saves*. A draft that is open in Jianying, or was opened without saving, still looks like
  untouched plain JSON — and Jianying later saves its in-memory copy over any change made on disk.
  "Still plain JSON" does not mean "never opened". (Signs it was opened: a `Timelines/` folder or a
  `.locked` file in the draft folder.)
- **Drafts point to media by absolute path.** Moving or renaming the source video (or an export
  left in Downloads) turns the clips "offline". Copy files to a stable folder before building a
  draft on them.
- **Two separate subtitle tracks overlapped** whenever a line wrapped: Jianying grows a text box up
  and down from its centre. Use one text box per subtitle with a style range per language.
- **Cut parts are hidden, not deleted.** Each clip plays a range of the original file, so the
  playhead jumps at every cut and a clip's edge can be dragged out to bring removed audio back.
  This is expected, not a bug.
- **Jianying exports 44.1 kHz stereo, about 3 dB quieter than a mono source.** Don't read that as
  an editing choice when comparing someone's export with jianjian's output.

**Models**

- **Qwen2.5-3B is not open source** ("qwen-research" license). The low-RAM fallback is Qwen2.5-1.5B.

## Troubleshooting

| Problem | Fix |
|---|---|
| `jianjian is not set up yet` | `bash setup.sh` |
| `jianjian: command not found` | Add `~/.local/bin` to your PATH, or run `bin/jianjian` from the repo |
| Kdenlive crashes at startup | On macOS 27, install [Kdenlive 25.12.2](https://download.kde.org/Attic/kdenlive/25.12/macOS/) instead of 26.x (`jianjian doctor` warns). Kdenlive's first run also shows a Quick Setup dialog: click Start Editing. |
| Media offline in Kdenlive | The source video was moved or renamed. Put it back, or rerun jianjian. |
| Model download fails or is slow | Setup is resumable, so re-run it. In mainland China, `export HF_ENDPOINT=https://hf-mirror.com` first. |
| Subtitles too long | `--max-chars 16` for shorter lines |
| Cuts feel too aggressive | A gentler preset (`podcast`, `interview`), or raise `--keep-pause` |
| Wrong language on a section | `--lang zh` for an all-Chinese show, or fix the lines in `cues.json` and rerun with `--cues` |
| No burned-in subtitles in the MP4 | No ffmpeg with libass was found. jianjian prefers an ffmpeg with libass and falls back to the one bundled with imageio-ffmpeg; Homebrew's ffmpeg 8+ has none. Re-run `setup.sh`, or set `JIANJIAN_FFMPEG` to an ffmpeg with libass. |
| `ERROR: need an arm64 Python` | `brew install python@3.12`, or install `uv` |

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Run the unit tests
with `.venv/bin/python -m pytest` (they need no models).

## License

jianjian is released under the [MIT License](LICENSE). It downloads third-party models and
packages under their own licenses; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
