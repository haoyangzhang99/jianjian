# Full-screen visuals with the speaker in a window (`jianjian visuals`)

Here the visuals are the picture: the speaker fills the frame for the hook, then moves into a big
window beside the content or a small one in a corner while a scene fills the page, with the
subtitles and a progress line inside the page. `--animations` can't do this (it overlays clips on
the full-frame recording), so `jianjian visuals` builds one HyperFrames page for the whole video
and renders it directly.

1. **The clean cut first**, finished and approved, with `--no-burn` (the page draws its own
   subtitles). For a short video, cut with `--speed 1.2` here: the page is then built on the final
   timing and nothing is sped up afterwards.
2. **Start a project:** `jianjian visuals new <edit folder> [--subs zh|en|bi|none] [--template plain]`
   writes `<edit folder>_visuals/` with `visuals.json`, `scenes/00_examples.html` (example scenes
   to copy, all inside a comment) and an empty `chapters.tsv`. The `plain` template is neutral (light
   page, white cards, one blue accent). If the user has a template of their own, pass its folder;
   a template is `template.html` with the same placeholders, plus optional `examples.html` and
   `assets/`.
3. **Write the scenes** in `scenes/*.html` (read in file-name order), one per passage:
   `<scene id="steps" from="the first one is" spk="small"> … </scene>`.
   - Times are **anchors**: words as the speaker says them (copy them from the edit's `.srt`), found
     in the transcript and mapped through the cut and the speed. `#2:` in front = the second time
     they are said, `+0.3` / `-0.2` behind = offset, `^` = the scene's start. A re-cut moves
     everything with the words; there are no seconds to update.
   - A scene ends where the next starts, or at its own `to="…"`. Between scenes more than 0.6 s
     apart the speaker fills the frame again.
   - `spk`: `full`, `big` (the content goes in `.L`, beside or under the window) or `small` (the
     content goes in `.F`, the whole page but the corner).
   - On elements: `data-at` (appears), `data-out`, `data-lit` (dim until said), `data-fill` (the
     answer replaces a grey box), `data-strike`, `data-draw` (an svg path with `pathLength="1"`),
     `data-grow`, `data-pop`. Anything else: `<script type="scene">JJ.hooks.<id> = (tl, S, el) => {…}</script>`.
   - `chapters.tsv`: `name<TAB>first words` per line; ticks on the progress line.
   - In this layout an empty page looks broken: fill every long passage with a scene, and turn
     moments that meant "back to the speaker" into `spk="big"` scenes.
   - **Two language versions** (`visuals new --versions en,zh`, the edit made with `--subs bi`): one
     video with English subtitles and English text on the page, one with Chinese. Write every text
     once for both: `<t en="What happened" zh="发生了什么"></t>`; an element with `lang="en"` or
     `lang="zh"` shows only in that version. Anchors stay words as spoken. The renders are
     `sample_en.mp4` / `sample_zh.mp4` (`visuals_*.mp4` for the whole video); `--version en` makes
     only one. Check the stills of both: Chinese and English lines differ in length, and a
     heading that fits in one can wrap in the other.
4. **Look and sample:** `jianjian visuals render <project> --until 25` builds the page, cuts the
   speaker picture and sound into `hf/assets/` and renders `sample.mp4` (Node.js needed; the first
   run downloads HyperFrames). `jianjian frames sample.mp4 <t1> <t2> <t3>` gives three stills: the
   first move into a window, the most text-heavy scene and the densest one. Show the user the stills
   and the sample and wait for their OK; when the look is still open, change the template's colours
   and fonts (copy the template folder) and render the same moments again, so they choose from
   pictures. The face is cropped from `focus` in `visuals.json` (fractions of the frame: x, y, w, h);
   set it when the window shows the wrong part of the picture, and `layout` to move the windows.
5. **The whole video:** `jianjian visuals build <project>` warns about any anchor outside its scene;
   then `jianjian visuals render <project>` → `visuals.mp4` (about a minute per minute of 1080p at
   30 fps). Check with `jianjian frames visuals.mp4 --count 12`, look at every scene change, and
   listen at a few points: the sound is the edit's own, held 1.5 s past the last word.
6. A second-language version keeps the same timing: copy the scenes, swap the text, and pass
   `--subs en`. Latin text is much wider than Chinese at the same size, so check every line again.
