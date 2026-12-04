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
  at startup there (see [docs/PITFALLS.md](docs/PITFALLS.md) → Kdenlive). Elsewhere `brew install --cask kdenlive` is fine.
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
jianjian frames ~/Videos/episode_edit/episode_edited.mp4 0:12 1:03 --count 6   # stills in one image
jianjian visuals new ~/Videos/talk_edit        # visuals that fill the screen, the speaker in a window
jianjian visuals render ~/Videos/talk_edit_visuals --until 25   # a sample (needs Node.js)
jianjian visuals new ~/Videos/talk_edit --versions en,zh   # an English and a Chinese video from one edit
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
| `--sub-style outline\|box\|bold` | outline | Subtitle look: white with a thin outline; on a dark box (bright or busy pictures); bigger and bold (short videos) |
| `--sub-order zh\|en` | zh | Bilingual subtitles: which language is the first, larger line |
| `--max-chars N` | by style | Chinese characters per subtitle line (default: what fits the style and orientation, e.g. 20 horizontal, 16 vertical) |
| `--glossary FILE` | | Term list for the translator, as `源词 = target` lines or JSON |
| `--cues FILE` | | Use a reviewed `cues.json` (fixed text and translations) |
| `--translations FILE` | | Import fixed or better translations (`{"id": "text"}`) |
| `--cards FILE` | | Explainer cards: `[{"at": src_seconds, "duration": 6, "title": "", "text": ""}]` |
| `--animations FILE` | | Explainer animations over the talk: `[{"html": "page.html", "from": src_seconds, "to": src_seconds, "beats": {"name": src_seconds}, "data": {}}]`. Each page is a [HyperFrames](https://github.com/heygen-com/hyperframes) composition (needs Node.js 22+), rendered to a transparent clip on its own track; see skill/reference/animations.md and the starter `skill/animations/steps.html`. |
| `--project none\|kdenlive` | none | Also write a Kdenlive project to adjust the edit by hand |
| `--project-name NAME` | `<name>_auto_<date>` | Name of the Kdenlive project |
| `--no-render` | | Skip the MP4 (e.g. only subtitles, or only the project) |
| `--no-burn` / `--soft-subs` | | Don't burn in subtitles / also add selectable subtitle tracks |
| `--fps N` | the source's | Timeline frame rate (24, 25, 30, 48, 50 or 60; the source's rate rounded, 30 for anything unusual); every cut is snapped to this frame grid |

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
  without keeping the pitch (docs/PITFALLS.md → Kdenlive).
- **Explainer animations** (`--animations`, prototype): the agent picks the moments and writes the
  pages; jianjian times them to the words, renders them with HyperFrames and overlays them. On the
  test recording: two 30-s animations rendered in about 12 s each, every step appeared on its word
  after cuts and 1.05×, and the MP4's sync probes stayed within 10 ms.
- **Chinese and mixed zh/en audio:** the code paths exist but are not yet tested on real audio.
- **Scripted solo talks with retakes** (`jianjian talk transcript / diff / plan / assemble / verify`;
  skill/reference/marking-transcript.md): the speaker marks a transcript, and jianjian drops the
  deleted takes, swaps in re-recorded sentences and checks the result word by word before the pause cut. Used on one 25-minute
  English talk (39 lines deleted, 4 sentences re-recorded, 14.5 min at 1.2×); the agent still
  flags the lines and checks the result word by word.

**Manual**

- Exporting from inside Kdenlive (Render); jianjian's MP4 is the automated export.
- Edits made by hand in Kdenlive. To change something automated, rerun jianjian; it writes a new
  project.
- Listening to the cuts before publishing.

**Unsupported**

- Jianying (剪映) drafts: removed in 2026-12 (see docs/PITFALLS.md → History). Drop the MP4 into Jianying
  if you want its music, stickers or effects.
- Speaker labels (diarization).

## Pitfalls

Every mistake found while building and using jianjian, by topic (Kdenlive, transcription, cutting,
subtitles, rendering, code, the brief, models): [docs/PITFALLS.md](docs/PITFALLS.md). Read the
topic before changing that part, and add what you run into.

## Troubleshooting

| Problem | Fix |
|---|---|
| `jianjian is not set up yet` | `bash setup.sh` |
| `jianjian: command not found` | Add `~/.local/bin` to your PATH, or run `bin/jianjian` from the repo |
| Kdenlive crashes at startup | On macOS 27, install [Kdenlive 25.12.2](https://download.kde.org/Attic/kdenlive/25.12/macOS/) instead of 26.x (`jianjian doctor` warns). Kdenlive's first run also shows a Quick Setup dialog: click Start Editing. |
| Media offline in Kdenlive | The source video was moved or renamed. Put it back, or rerun jianjian. |
| Model download fails or is slow | Setup is resumable, so re-run it. In mainland China, `export HF_ENDPOINT=https://hf-mirror.com` first. |
| Subtitles too long | `--max-chars 12` for shorter lines (or `--sub-style` for another size) |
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
