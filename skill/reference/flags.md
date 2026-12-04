# Map the request to flags

| User says | Flags |
|---|---|
| pause pace | from the brief ([SKILL.md](../SKILL.md) §0); `--preset NAME` only to override it |
| for Douyin / 小红书 / Shorts / 短视频 | suggest `--preset shorts` and the 3/15/30 s opening plan ([short-video-opening.md](short-video-opening.md)) |
| open on a later line / cold open / 先放高光 | `--hook START-END` (source time; `--hook-mode move` to not repeat it), [short-video-opening.md](short-video-opening.md) |
| put this clip / scene / B-roll in / 插入片段 | `--insert AT=CLIP` (source time; plays at normal speed with its own sound), [fillers-review.md](fillers-review.md) |
| exact numbers ("cut pauses over 1.5 s down to 0.5 s") | `--max-pause 1.5 --keep-pause 0.5` |
| don't cut anything / subtitles only | `--no-cut` |
| remove filler words / uh, um / 去掉嗯啊、口头禅 | `--cut-fillers`, then review ([fillers-review.md](fillers-review.md)) |
| make it faster / speed up / 加速 | `--speed 1.05` (subtle) or `1.1` (brisk); keep conversations ≤ 1.15. A short-video solo talk is always `1.2` ([short-video-opening.md](short-video-opening.md)) |
| bilingual subtitles (default) | `--subs bi` |
| Chinese only / English only / no subtitles | `--subs zh` / `--subs en` / `--subs none` |
| subtitle look / 字幕样式 | `--sub-style outline` (default: white, thin outline), `box` (on a dark box, for bright or busy pictures), `bold` (bigger and bold, the short-video look). Line length follows the style and the orientation; show the user stills (`jianjian frames`) when they are choosing |
| English on top (the larger line) / 英文在上 | `--sub-order en` |
| shorter subtitle lines | `--max-chars 12` (default: what fits, e.g. 20 horizontal, 16 vertical) |
| the podcast is all Chinese (more accurate) | `--lang zh` (default `auto` handles mixed zh/en speakers) |
| don't burn subtitles into the MP4 | `--no-burn` (add `--soft-subs` for selectable tracks) |
| a project to adjust by hand / open it in Kdenlive | `--project kdenlive` |
| only the Kdenlive project, no export | `--project kdenlive --no-render` |
| name the project | `--project-name "..."` |
| for Jianying / 剪映 | not supported any more: give them the MP4 to drop into Jianying |
| term list for translation | `--glossary terms.txt` (lines `源词 = target`) |
| explainer animation / 演示动画 / show a diagram while I talk | `--animations animations.json` (HyperFrames pages, source time), [animations.md](animations.md) |
| scripted solo talk (口播) / retakes / 有几句说了两三遍 / give me a transcript to mark | the `clean` question's `script` option ([SKILL.md](../SKILL.md) §0, recommended when there is a script); then the transcript, their edit, the assembled source, [marking-transcript.md](marking-transcript.md) |
| a different frame rate from the recording's | `--fps 30` (the default follows the source: a 60-fps phone video is edited at 60, a 29.97 call at 30) |
| show me what it looks like at 0:12 / a few stills / 截图看看 | `JIANJIAN frames VIDEO 0:12 1:03 …` (or `--count 9`): one image, each still labelled with its time |
| visuals fill the screen, speaker in a small window / 人缩到小窗里 | one HyperFrames composition for the whole video, [small-window.md](small-window.md) |
| background music / 配乐 / sound effects | [music.md](music.md) |
| split the finished video into parts / pick highlights / 切片 / 高光 | `JIANJIAN clips VIDEO NAME=START-END ...`, [clips.md](../recipes/clips.md) |

Default output folder: next to the video, `<name>_edit/`. Never pass paths you haven't checked exist.
