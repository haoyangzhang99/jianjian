---
name: jianjian
description: Edit a podcast/meeting video on this Mac — remove long pauses, add synchronized Chinese+English subtitles, optional explainer cards, export an MP4 (and, on request, an editable Kdenlive project). Use when the user asks to edit/cut/subtitle a podcast or episode, "剪播客", "去掉停顿", "加双语字幕", or to make a Kdenlive project from a recording, including short videos for Douyin (抖音), Xiaohongshu (小红书) or Shorts, a scripted solo talk with retakes to remove, and explainer visuals over the talk or filling the screen with the speaker in a small window. Also use it to split a finished episode into parts or pick and cut highlights ("切片", "高光", "clips", "highlights") for Douyin, TikTok, Reels or Shorts.
---

# Local video editing → MP4 (jianjian)

Everything runs locally. Tool: the `jianjian` command (`setup.sh` links it into `~/.local/bin`); call it
`JIANJIAN` below. If it isn't on the PATH, it is `bin/jianjian` in the jianjian repo — this skill folder is a
symlink into that repo, so the repo is the parent of this file's real location. If `JIANJIAN doctor` says it
isn't set up, run `bash <repo>/setup.sh` first.

## 0. Before every new video: intake, at most four questions, a confirmation sheet

Don't guess settings and don't ask about parameters. Ask about the video; jianjian derives the
settings. Nothing is edited before the user says yes to the confirmation sheet.

1. **Intake.** `JIANJIAN intake <video>...` prints JSON: facts read from the files (orientation,
   length, frame rate, spoken language, a script next to them, answers a planning tool already
   wrote in a `brief_answers.json`) and `questions`, only the ones still open (at most four), each
   with options, a recommended option and the reason, in Chinese (`zh`) and English (`en`).
2. **Ask** the open questions in one message, in the user's language: use the `zh` or `en` wording
   as given; for another language translate the meaning and keep every option. Put the recommended
   option first and say why in a few words. Don't add questions; style, pace and visuals are chosen
   later from screenshots or a sample, not up front.
   - First look for `editing-style.local.md` in the jianjian repo ([reference/editing-style.md](reference/editing-style.md)). If it has this kind of
     video, ask one question instead: "和上次一样吗？" with last time's answers listed.
3. **Brief.** Write their answers to a JSON file (`{"type": …, "platforms": …, "clean": …,
   "subtitles": …}`, option ids; `"speed"` only if they asked for one) and run
   `JIANJIAN brief <video>... --answers answers.json --language <intake's language> --ui-lang zh|en`.
   It writes `<out>/brief.json` and prints the confirmation sheet and the commands that follow.
4. **Confirm.** Give the user the sheet word for word (it says what will be done, what won't,
   what they need to do, and roughly how long). Only after they say yes: `JIANJIAN brief --confirm
   <out>`. If they change something, write the new answers and run `brief` again.
5. **Run** the printed commands. `JIANJIAN edit <video>` takes its settings from the confirmed brief
   in its output folder (or `--brief FILE`, e.g. for an assembled talk); flags on the command line
   still override it. Follow the recipe for the video type (§1) and stop at each checkpoint the brief
   lists (`checkpoints`) to show the user what it names before going on.

Explicit flags without a brief still work, for reruns and tests: `--preset` (or
`--max-pause S --keep-pause S`, or `--no-cut`) is then required; [reference/flags.md](reference/flags.md)
maps requests to flags. The presets:

| Preset | Pauses longer than | become | Best for |
|---|---|---|---|
| `shorts` | 0.5 s | 0.25 s | Shorts / Reels / TikTok, one speaker, fastest pace |
| `youtube` | 0.6 s | 0.3 s | YouTube talking head, one speaker |
| `conversation` | 0.6 s | 0.35 s | YouTube conversation, 2+ speakers (keeps turn-taking natural) |
| `podcast` | 0.75 s | 0.4 s | Podcast / long-form listening, relaxed pace |
| `interview` | 1.0 s | 0.6 s | Slow, reflective interview; keeps thinking pauses |

jianjian makes an MP4. Add a Kdenlive project (`--project kdenlive`) only when they want to adjust
the edit by hand ("open it in Kdenlive", "我想自己再调"); don't ask otherwise. Jianying (剪映)
drafts are no longer made: if they want Jianying's music or stickers, tell them to drop the MP4
into Jianying.

## 1. The recipe for each video type

After the brief, read the recipe for its `type` and follow it; it says which reference to read at
which step. Paths are relative to this skill folder.

| `type` | What it is | Recipe |
|---|---|---|
| `talk` | one person to camera, just the edit | [recipes/talk.md](recipes/talk.md) |
| `talk-visuals` | one person to camera, with explainer visuals | [recipes/talk-visuals.md](recipes/talk-visuals.md) |
| `episode` | a conversation or podcast, highlights too when it also goes to short-video feeds | [recipes/episode.md](recipes/episode.md) |
| `clips` | a finished video cut into short clips | [recipes/clips.md](recipes/clips.md) |

Reference, read when a recipe or the user's request leads there:

| File | For |
|---|---|
| [reference/flags.md](reference/flags.md) | what the user said → which flag |
| [reference/short-video-opening.md](reference/short-video-opening.md) | Douyin / Xiaohongshu / Shorts / Reels / TikTok: speed, loudness, the 3 / 15 / 30 s opening, cold opens |
| [reference/marking-transcript.md](reference/marking-transcript.md) | a scripted talk: the transcript the speaker marks, then the assembled source |
| [reference/fillers-review.md](reference/fillers-review.md) | `--cut-fillers`: fillers, content cuts, B-roll and inserted clips |
| [reference/subtitles-review.md](reference/subtitles-review.md) | fixing subtitles and translations before publishing; cards |
| [reference/animations.md](reference/animations.md) | explainer animations over the talk (`--animations`) |
| [reference/small-window.md](reference/small-window.md) | visuals fill the screen, the speaker in a small window |
| [reference/music.md](reference/music.md) | music and sound effects |
| [reference/editing-style.md](reference/editing-style.md) | remembering how this user edits (`editing-style.local.md`) |

## 2. Run

```bash
JIANJIAN edit "/path/to/episode.mp4" [flags]
```
A 60-min episode takes roughly 15–20 min on Apple Silicon (measured: 15-min clip in 4.5 min).
Stages are cached in `<out>/work/`: re-running with different pause/subtitle/card settings skips
transcription; a different file under the same name is transcribed again. Use `--redo-asr` only
if the transcript itself is bad: hand fixes in `work/transcript.patch.json` (README → Settings) are
applied again afterwards. Each run writes a new MP4 (`_edited_2.mp4` …) and `job.json`; take the
MP4 path from `report.md`, and use `jianjian rerun <out>` to repeat a run.

## 3. Check and report

Read `<out>/report.md`. Report to the user: edited length and how much was removed, number of
subtitle lines, the MP4 path, the Kdenlive project if one was made (the `.kdenlive` file to open in
Kdenlive), and
any PROBLEMS lines. Also pass on what the report says about the source and the transcript: HDR
mapped to SDR, a phone's rotation, the loudness, and any "speech the whole-file transcript missed"
(jianjian has already transcribed those stretches on their own; if words are still missing there,
ask them to listen). For short-video platforms, also give the hook / value / roadmap times
([reference/short-video-opening.md](reference/short-video-opening.md)). Exit code 2 means a validation check failed — say which, don't claim success.

**Where to listen first.** `report.md` ends with "Listen to these first": the moments most likely
to sound wrong, in the exported video's time (m:ss.s), most important first: a word a pause cut
took out, a scrap of under 0.8 s left next to a content cut, content cuts, cut edges still in
sound, the joins around inserted clips and after a cold open, and speech without a subtitle. At
the brief's `final` checkpoint, give the user this list (translated into their language) with the
MP4 and ask them to listen to those places first; a beginner doesn't know which of a few hundred
cuts to check. Fix what they hear (a reviewed `fillers.json`, a transcript patch, `--cues`) before
calling the video done. An empty list still means: watch it through once.

## 4. Remember how this user edits

Read `editing-style.local.md` in the jianjian repo root (git-ignored) at the start of every job and
when reviewing cuts, fillers, subtitles and highlights; after the user accepts a video, offer once
to note what they chose. What goes in and what stays out: [reference/editing-style.md](reference/editing-style.md).

## 5. Cleaning up after the user approves

When the user says the video is done and asks to tidy up, list what you'd remove and how big it
is, ask about anything that was a deliverable (an earlier version, overlay clips), then move it to
a dated folder in the Trash (never `rm`; emptying the Trash is the user's call). Safe to remove:
render caches that duplicate exported files (`<out>/animations/` when no editor project uses it,
`work/animations/`), preview and snapshot folders, single QA frames once the contact sheets exist.
Keep the source, the edit folder's decisions (`cuts.json`, reviewed fillers and cues, patched
transcripts), the clean cut, the project sources needed to render again, and the final export.
Update the project's README and notes so they don't point at removed files.

## Rules

- Before the first edit on a Mac, run `JIANJIAN doctor`: on macOS 27, Kdenlive 26.04 and later crash
  at startup; tell the user to install Kdenlive 25.12.2 (docs/PITFALLS.md → Kdenlive).
- Never modify or delete the source video, an earlier MP4 or an existing Kdenlive project. jianjian
  only adds new ones (`_2`, `_3` on a name clash) and writes into the output folder.
- Export from inside Kdenlive (Render) is manual; jianjian's own MP4 export is the automated path.
